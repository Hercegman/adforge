"""Provider base: one place for timeout, retry with backoff, and cost logging.

A provider wraps one external API (LLM, image model, TTS). Stages never call an
API directly: they go through `Provider.call`, so every request is timed, retried
on transient errors, checked against the spend cap and written to the ledger.
"""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

import httpx

from adforge.config import BreakerCfg, RetryCfg, StageCfg
from adforge.costs import Ledger, SpendCapExceeded, StageRun
from adforge.models import Brief, Script, Verdict


class ProviderError(RuntimeError):
    """Permanent failure: bad request, bad key, refused content. Not retried."""


class RetryableError(ProviderError):
    """Transient failure: timeout, rate limit (429), server error (5xx). Retried."""


def raise_for_status(resp: httpx.Response) -> None:
    """Map an HTTP response to the two error classes above."""
    if resp.is_success:
        return
    detail = (
        f"{resp.request.method} {resp.request.url.host} -> {resp.status_code}: {resp.text[:300]}"
    )
    if resp.status_code in (408, 409, 425, 429) or resp.status_code >= 500:
        raise RetryableError(detail)
    raise ProviderError(detail)


class Provider:
    name = "base"

    def __init__(self, cfg: StageCfg, retry: RetryCfg, ledger: Ledger):
        self.cfg = cfg
        self.model = cfg.model
        self.retry = retry
        self.ledger = ledger

    def price(self, key: str) -> float:
        return float(self.cfg.prices.get(key, 0.0))

    async def call[T](
        self,
        stage: str,
        fn: Callable[[], Awaitable[tuple[T, float]]],
        *,
        estimate_usd: float = 0.0,
        scene: int | None = None,
    ) -> T:
        """Run `fn` with timeout and retries. `fn` returns (result, cost in USD)."""
        self.ledger.reserve(estimate_usd)
        started = time.monotonic()
        attempt = 0
        try:
            while True:
                attempt += 1
                try:
                    async with asyncio.timeout(self.retry.timeout_s):
                        result, cost = await fn()
                    break
                except (TimeoutError, httpx.TransportError, RetryableError) as exc:
                    if attempt >= self.retry.attempts:
                        raise ProviderError(
                            f"{self.name}/{stage}: gave up after {attempt} attempts: {exc!r}"
                        ) from exc
                    # Exponential backoff with jitter: wait 1s, 2s, 4s... plus a
                    # random part, so parallel workers do not retry in lockstep.
                    delay = min(
                        self.retry.max_delay_s, self.retry.base_delay_s * 2 ** (attempt - 1)
                    )
                    await asyncio.sleep(delay * random.uniform(0.5, 1.5))
        finally:
            self.ledger.release(estimate_usd)
        self.ledger.record(
            StageRun(
                stage=stage,
                provider=self.name,
                model=self.model,
                seconds=round(time.monotonic() - started, 3),
                cost_usd=cost,
                attempts=attempt,
                scene=scene,
            )
        )
        return result


class ScriptProvider(Protocol):
    async def write_script(self, brief: Brief, system: str, user: str) -> Script: ...


class ImageProvider(Protocol):
    async def generate_image(
        self, prompt: str, out: Path, *, reference: Path | None, seed: int | None, scene: int
    ) -> Path: ...


class TTSProvider(Protocol):
    async def synthesize(self, text: str, out: Path, *, scene: int) -> Path: ...


class JudgeProvider(Protocol):
    async def judge_image(
        self, image: Path, system: str, user: str, *, reference: Path | None, scene: int
    ) -> Verdict: ...


class Breaker:
    """Circuit breaker state for one provider."""

    def __init__(self, cfg: BreakerCfg):
        self.cfg = cfg
        self.failures = 0
        self.opened_at: float | None = None

    def allows(self) -> bool:
        if self.opened_at is None:
            return True
        # After the cooldown one call is let through to test the provider again.
        return time.monotonic() - self.opened_at >= self.cfg.cooldown_s

    def record(self, ok: bool) -> None:
        if ok:
            self.failures, self.opened_at = 0, None
            return
        self.failures += 1
        if self.failures >= self.cfg.failures:
            self.opened_at = time.monotonic()


class FallbackChain:
    """Providers for one capability, tried in order.

    Each provider already retries transient errors itself. The chain moves on when
    a provider gives up or its breaker is open. Any method call (generate_image,
    synthesize...) is forwarded to the first provider that succeeds.
    """

    def __init__(self, providers: list[Provider], breaker: BreakerCfg):
        self.links = [(p, Breaker(breaker)) for p in providers]

    def __getattr__(self, method: str):
        async def forward(*args, **kwargs):
            errors: list[str] = []
            for provider, breaker in self.links:
                if not breaker.allows():
                    errors.append(f"{provider.name}: skipped, breaker open")
                    continue
                try:
                    result = await getattr(provider, method)(*args, **kwargs)
                except SpendCapExceeded:
                    raise
                except ProviderError as exc:
                    breaker.record(ok=False)
                    errors.append(f"{provider.name}: {exc}")
                    continue
                breaker.record(ok=True)
                return result
            raise ProviderError(f"all providers failed for {method}: " + " | ".join(errors))

        return forward
