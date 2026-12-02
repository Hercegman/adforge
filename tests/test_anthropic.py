from types import SimpleNamespace

import pytest
from PIL import Image

from adforge.config import RetryCfg, StageCfg
from adforge.costs import Ledger
from adforge.models import Brief, Verdict
from adforge.providers.anthropic_llm import AnthropicJudge, AnthropicScript
from adforge.providers.base import ProviderError

CFG = StageCfg(
    provider="anthropic",
    model="claude-test",
    options={"effort": "low"},
    prices={"usd_per_mtok_input": 4.0, "usd_per_mtok_output": 20.0},
)
BRIEF = Brief(product_name="Lumio Flask", facts=["Cold."])


def stub(provider, reply):
    calls = []

    async def parse(**kwargs):
        calls.append(kwargs)
        if isinstance(reply, Exception):
            raise reply
        return reply

    provider.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    return calls


def reply(parsed, stop_reason="end_turn"):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=500)
    return SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed, usage=usage)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


async def test_judge_sends_reference_then_image_and_costs_tokens(tmp_path):
    ref, img = tmp_path / "ref.png", tmp_path / "img.png"
    for path in (ref, img):
        Image.new("RGB", (4, 4)).save(path)
    judge = AnthropicJudge(CFG, RetryCfg(), Ledger(1))
    calls = stub(judge, reply(Verdict(score=0.8, defects=[])))

    verdict = await judge.judge_image(img, "sys", "judge it", reference=ref, scene=2)

    assert verdict.score == 0.8
    call = calls[0]
    assert call["model"] == "claude-test" and call["output_format"] is Verdict
    assert call["output_config"] == {"effort": "low"}
    assert [b["type"] for b in call["messages"][0]["content"]] == [
        "text", "image", "text", "image", "text"
    ]  # fmt: skip
    # 1000 in * $4/M + 500 out * $20/M
    assert judge.ledger.total_usd == pytest.approx(0.014)
    assert judge.ledger.rows[0].scene == 2


async def test_refusal_is_a_permanent_error():
    script = AnthropicScript(CFG, RetryCfg(base_delay_s=0), Ledger(1))
    calls = stub(script, reply(None, stop_reason="refusal"))
    with pytest.raises(ProviderError, match="declined"):
        await script.write_script(BRIEF, "sys", "user")
    assert len(calls) == 1


async def test_truncated_reply_is_retried():
    script = AnthropicScript(CFG, RetryCfg(attempts=2, base_delay_s=0), Ledger(1))
    calls = stub(script, reply(None, stop_reason="max_tokens"))
    with pytest.raises(ProviderError, match="gave up after 2"):
        await script.write_script(BRIEF, "sys", "user")
    assert len(calls) == 2


async def test_missing_credentials_message():
    script = AnthropicScript(CFG, RetryCfg(), Ledger(1))
    stub(script, TypeError("Could not resolve authentication method"))
    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        await script.write_script(BRIEF, "sys", "user")
