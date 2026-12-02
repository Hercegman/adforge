"""Stage 3: voiceover per scene. The measured audio length drives the scene length."""

import asyncio
from pathlib import Path

from adforge.config import Config
from adforge.ffmpeg import duration
from adforge.models import Script
from adforge.providers.base import TTSProvider


async def generate_audio(
    cfg: Config, provider: TTSProvider, script: Script, work: Path
) -> list[tuple[Path, float]]:
    """Returns (audio file, seconds) per scene."""
    gate = asyncio.Semaphore(cfg.concurrency)

    async def one(i: int, text: str) -> tuple[Path, float]:
        async with gate:
            path = await provider.synthesize(text, work / f"scene_{i:02d}.mp3", scene=i)
        return path, await duration(path)

    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(one(i, s.voiceover)) for i, s in enumerate(script.scenes)]
    return [t.result() for t in tasks]
