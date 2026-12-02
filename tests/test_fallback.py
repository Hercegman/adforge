import pytest

from adforge.config import BreakerCfg
from adforge.costs import SpendCapExceeded
from adforge.providers.base import FallbackChain, ProviderError


class Stub:
    def __init__(self, name, error=None):
        self.name, self.error, self.calls = name, error, 0

    async def generate_image(self, prompt):
        self.calls += 1
        if self.error:
            raise self.error
        return f"{self.name}:{prompt}"


async def test_falls_back_when_primary_fails():
    primary, backup = Stub("fal", ProviderError("down")), Stub("replicate")
    chain = FallbackChain([primary, backup], BreakerCfg())
    assert await chain.generate_image("x") == "replicate:x"


async def test_primary_is_used_when_healthy():
    primary, backup = Stub("fal"), Stub("replicate")
    chain = FallbackChain([primary, backup], BreakerCfg())
    assert await chain.generate_image("x") == "fal:x"
    assert backup.calls == 0


async def test_all_failing_reports_every_provider():
    chain = FallbackChain(
        [Stub("fal", ProviderError("down")), Stub("replicate", ProviderError("401"))], BreakerCfg()
    )
    with pytest.raises(ProviderError, match="fal: down.*replicate: 401"):
        await chain.generate_image("x")


async def test_breaker_skips_a_dead_provider_then_retests_it():
    primary, backup = Stub("fal", ProviderError("down")), Stub("replicate")
    chain = FallbackChain([primary, backup], BreakerCfg(failures=2, cooldown_s=60))
    for _ in range(5):
        await chain.generate_image("x")
    assert primary.calls == 2  # breaker opened after 2 failures
    assert backup.calls == 5

    breaker = chain.links[0][1]
    breaker.opened_at -= 61  # cooldown over
    primary.error = None
    assert await chain.generate_image("x") == "fal:x"
    assert breaker.failures == 0


async def test_spend_cap_is_not_a_reason_to_try_the_next_provider():
    primary, backup = Stub("fal", SpendCapExceeded("cap")), Stub("replicate")
    chain = FallbackChain([primary, backup], BreakerCfg())
    with pytest.raises(SpendCapExceeded):
        await chain.generate_image("x")
    assert backup.calls == 0
