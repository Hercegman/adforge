"""Claude API providers: script writer and image judge.

Both use structured outputs: the API is given a schema (a pydantic model) and
guarantees the reply is JSON that matches it, so there is no "parse the LLM text
and hope" step.
"""

import base64
import mimetypes
from pathlib import Path

import anthropic
from pydantic import BaseModel

from adforge.config import RetryCfg, StageCfg
from adforge.costs import Ledger
from adforge.models import Brief, Script, Verdict
from adforge.providers.base import Provider, ProviderError, RetryableError

# Lets the API re-run a request on another Claude model if a safety classifier
# declines it, inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def image_block(path: Path) -> dict:
    """Images go to the API as base64 text inside the message."""
    media_type = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.standard_b64encode(path.read_bytes()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, cfg: StageCfg, retry: RetryCfg, ledger: Ledger):
        super().__init__(cfg, retry, ledger)
        # Retries happen in Provider.call, so the SDK's own retries are off.
        self.client = anthropic.AsyncAnthropic(max_retries=0)

    async def ask[T: BaseModel](
        self, stage: str, system: str, content: str | list, schema: type[T], scene: int | None
    ) -> T:
        async def run() -> tuple[T, float]:
            try:
                resp = await self.client.beta.messages.parse(
                    model=self.model,
                    max_tokens=int(self.cfg.options.get("max_tokens", 16000)),
                    system=system,
                    messages=[{"role": "user", "content": content}],
                    output_format=schema,
                    output_config={"effort": self.cfg.options.get("effort", "medium")},
                    betas=[FALLBACK_BETA],
                    fallbacks="default",
                )
            except TypeError as exc:
                # The SDK raises TypeError when it finds no API key or login.
                if "authentication" not in str(exc):
                    raise
                raise ProviderError("anthropic: no credentials, set ANTHROPIC_API_KEY") from exc
            except (anthropic.RateLimitError, anthropic.APIConnectionError) as exc:
                raise RetryableError(str(exc)) from exc
            except anthropic.APIStatusError as exc:
                if exc.status_code >= 500:
                    raise RetryableError(str(exc)) from exc
                raise ProviderError(f"anthropic {exc.status_code}: {exc.message}") from exc

            if resp.stop_reason == "refusal":
                raise ProviderError("anthropic: request was declined (stop_reason=refusal)")
            if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
                raise RetryableError(
                    f"anthropic: incomplete reply (stop_reason={resp.stop_reason})"
                )

            cost = (
                resp.usage.input_tokens * self.price("usd_per_mtok_input")
                + resp.usage.output_tokens * self.price("usd_per_mtok_output")
            ) / 1_000_000
            return resp.parsed_output, cost

        return await self.call(stage, run, estimate_usd=self.price("estimate_usd"), scene=scene)


class AnthropicScript(AnthropicProvider):
    async def write_script(self, brief: Brief, system: str, user: str) -> Script:
        return await self.ask("script", system, user, Script, None)


class AnthropicJudge(AnthropicProvider):
    async def judge_image(
        self, image: Path, system: str, user: str, *, reference: Path | None, scene: int
    ) -> Verdict:
        content: list = []
        if reference:
            content += [
                {"type": "text", "text": "Product reference photo:"},
                image_block(reference),
            ]
        content += [
            {"type": "text", "text": "Generated image to judge:"},
            image_block(image),
            {"type": "text", "text": user},
        ]
        return await self.ask("image_qa", system, content, Verdict, scene)
