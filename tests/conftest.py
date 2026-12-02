import shutil
from pathlib import Path

import pytest

from adforge.config import Config, load_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg() -> Config:
    cfg = load_config(ROOT / "config.yaml")
    cfg.use_fake_providers()
    cfg.retry.base_delay_s = 0.0
    return cfg


def pytest_collection_modifyitems(items):
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    skip = pytest.mark.skip(reason="ffmpeg not installed")
    for item in items:
        if "ffmpeg" in item.keywords:
            item.add_marker(skip)
