import asyncio

import pytest

from adforge.config import RetryCfg, StageCfg
from adforge.costs import Ledger, SpendCapExceeded
from adforge.providers.base import Provider, ProviderError, RetryableError


def make(attempts=3, timeout_s=5.0, cap=1.0) -> Provider:
    retry = RetryCfg(attempts=attempts, timeout_s=timeout_s, base_delay_s=0.0)
    return Provider(StageCfg(provider="test", model="m"), retry, Ledger(cap))


async def test_retries_transient_errors_then_logs_cost():
    p, calls = make(), 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RetryableError("503")
        return "ok", 0.25

    assert await p.call("images", flaky, scene=2) == "ok"
    row = p.ledger.rows[0]
    assert (row.attempts, row.cost_usd, row.scene, row.stage) == (3, 0.25, 2, "images")
    assert p.ledger.by_stage()["images"]["retries"] == 2


async def test_gives_up_after_max_attempts():
    p, calls = make(attempts=2), 0

    async def down():
        nonlocal calls
        calls += 1
        raise RetryableError("503")

    with pytest.raises(ProviderError, match="gave up after 2 attempts"):
        await p.call("images", down)
    assert calls == 2
    assert p.ledger.rows == []


async def test_permanent_error_is_not_retried():
    p, calls = make(), 0

    async def bad_request():
        nonlocal calls
        calls += 1
        raise ProviderError("400")

    with pytest.raises(ProviderError, match="400"):
        await p.call("images", bad_request)
    assert calls == 1


async def test_timeout_counts_as_transient():
    p, calls = make(attempts=2, timeout_s=0.01), 0

    async def slow():
        nonlocal calls
        calls += 1
        await asyncio.sleep(1)
        return "never", 0.0

    with pytest.raises(ProviderError, match="gave up"):
        await p.call("images", slow)
    assert calls == 2


async def test_spend_cap_stops_before_the_call():
    p, calls = make(cap=0.10), 0

    async def paid():
        nonlocal calls
        calls += 1
        return "ok", 0.06

    await p.call("images", paid, estimate_usd=0.06)
    with pytest.raises(SpendCapExceeded):
        await p.call("images", paid, estimate_usd=0.06)
    assert calls == 1


async def test_parallel_calls_cannot_overshoot_the_cap_together():
    p = make(cap=0.10)

    async def paid():
        await asyncio.sleep(0.01)
        return "ok", 0.06

    results = await asyncio.gather(
        *(p.call("images", paid, estimate_usd=0.06) for _ in range(3)), return_exceptions=True
    )
    assert sum(r == "ok" for r in results) == 1
    assert sum(isinstance(r, SpendCapExceeded) for r in results) == 2
