"""Maps the provider names used in config.yaml to classes."""

from dataclasses import dataclass

from adforge.config import Config, StageCfg
from adforge.costs import Ledger
from adforge.providers.anthropic_llm import AnthropicJudge, AnthropicScript
from adforge.providers.base import (
    FallbackChain,
    ImageProvider,
    JudgeProvider,
    ScriptProvider,
    TTSProvider,
)
from adforge.providers.elevenlabs import ElevenLabsTTS
from adforge.providers.fake import FakeImage, FakeJudge, FakeScript, FakeTTS
from adforge.providers.fal import FalImage
from adforge.providers.replicate import ReplicateImage

TABLES = {
    "script": {"fake": FakeScript, "anthropic": AnthropicScript},
    "images": {"fake": FakeImage, "fal": FalImage, "replicate": ReplicateImage},
    "image_qa": {"fake": FakeJudge, "anthropic": AnthropicJudge},
    "audio": {"fake": FakeTTS, "elevenlabs": ElevenLabsTTS},
}


@dataclass
class Providers:
    script: ScriptProvider
    images: ImageProvider
    judge: JudgeProvider | None
    audio: TTSProvider


def build(capability: str, stage: StageCfg, cfg: Config, ledger: Ledger):
    """Primary provider plus its fallbacks, wrapped in one chain."""
    table = TABLES[capability]
    links = []
    for item in [stage, *stage.fallbacks]:
        if item.provider not in table:
            raise ValueError(
                f"unknown {capability} provider '{item.provider}', known: {sorted(table)}"
            )
        links.append(table[item.provider](item, cfg.retry, ledger))
    return FallbackChain(links, cfg.breaker)


def build_providers(cfg: Config, ledger: Ledger) -> Providers:
    return Providers(
        script=build("script", cfg.script, cfg, ledger),
        images=build("images", cfg.images, cfg, ledger),
        judge=build("image_qa", cfg.image_qa, cfg, ledger) if cfg.image_qa.enabled else None,
        audio=build("audio", cfg.audio, cfg, ledger),
    )
