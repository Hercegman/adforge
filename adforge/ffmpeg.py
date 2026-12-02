"""Thin async wrappers around the ffmpeg and ffprobe binaries."""

import asyncio
import json
from pathlib import Path


class FFmpegError(RuntimeError):
    pass


async def _run(*cmd: str, cwd: Path | None = None) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await proc.communicate()
    if proc.returncode != 0:
        raise FFmpegError(
            f"{cmd[0]} exited {proc.returncode}:\n{err.decode(errors='replace')[-1500:]}"
        )
    return out.decode()


async def ffmpeg(*args: str, cwd: Path | None = None) -> None:
    await _run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, cwd=cwd)


async def probe(path: Path) -> dict:
    out = await _run(
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)
    )
    return json.loads(out)


async def duration(path: Path) -> float:
    return float((await probe(path))["format"]["duration"])
