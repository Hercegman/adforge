"""Loads config.yaml. Models, prices, thresholds and prompt paths live there, not in code."""

from pathlib import Path

import yaml
from pydantic import BaseModel


class RetryCfg(BaseModel):
    attempts: int = 3
    timeout_s: float = 120
    base_delay_s: float = 1.0
    max_delay_s: float = 20.0


class OutputCfg(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 30
    loudness_lufs: float = -14
    scene_pad_s: float = 0.35
    min_scene_s: float = 1.5


class CaptionCfg(BaseModel):
    font_file: Path | None = None
    font_size: int = 64
    words_per_chunk: int = 4
    max_chars_per_line: int = 24


class StageCfg(BaseModel):
    """One pipeline step: which provider and model, plus provider options and prices."""

    provider: str
    model: str = ""
    options: dict = {}
    prices: dict[str, float] = {}
    # Tried in order when the provider above keeps failing.
    fallbacks: list["StageCfg"] = []


class ScriptCfg(StageCfg):
    prompt: Path = Path("prompts/script_v1.md")
    min_scenes: int = 4
    max_scenes: int = 6


class ImageQaCfg(StageCfg):
    enabled: bool = True
    prompt: Path = Path("prompts/image_judge_v1.md")
    pass_score: float = 0.7
    max_regenerations: int = 2


class BreakerCfg(BaseModel):
    """Circuit breaker: after `failures` failed calls in a row a provider is
    skipped for `cooldown_s`, so a provider that is down does not slow every call."""

    failures: int = 3
    cooldown_s: float = 60


class Config(BaseModel):
    spend_cap_usd: float
    concurrency: int = 4
    style: str = ""
    retry: RetryCfg = RetryCfg()
    breaker: BreakerCfg = BreakerCfg()
    output: OutputCfg = OutputCfg()
    captions: CaptionCfg = CaptionCfg()
    script: ScriptCfg
    images: StageCfg
    image_qa: ImageQaCfg
    audio: StageCfg
    root: Path = Path(".")

    def use_fake_providers(self) -> None:
        """Offline mode: no network, no keys, zero cost. Used by tests and CI."""
        for stage in (self.script, self.images, self.image_qa, self.audio):
            stage.provider = "fake"
            stage.model = "fake"
            stage.prices = {}
            stage.fallbacks = []


def load_config(path: Path) -> Config:
    data = yaml.safe_load(path.read_text())
    cfg = Config.model_validate(data)
    cfg.root = path.resolve().parent
    return cfg
