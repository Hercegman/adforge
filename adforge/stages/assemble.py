"""Stage 4: ffmpeg assembly. Stills get a camera move and burned captions, then all
scenes are joined and the audio is normalised to the target loudness."""

import asyncio
import subprocess
import textwrap
from pathlib import Path

from adforge.config import Config
from adforge.ffmpeg import ffmpeg
from adforge.models import Camera, Script

ZOOM = 0.12  # how far a camera move travels, as a fraction of the frame


def camera_filter(camera: Camera, frames: int, cfg: Config) -> str:
    """Ken Burns effect: a slow zoom or pan over a still image, via ffmpeg zoompan.

    The image is first scaled to 2x the output size, because zoompan moves in
    whole pixels and a small source makes the motion visibly jitter.
    """
    w, h, fps = cfg.output.width, cfg.output.height, cfg.output.fps
    p = f"(on/{max(frames - 1, 1)})"  # progress 0..1, `on` is the output frame number
    centre_x, centre_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    z, x, y = "1", centre_x, centre_y
    if camera == Camera.zoom_in:
        z = f"1+{ZOOM}*{p}"
    elif camera == Camera.zoom_out:
        z = f"1+{ZOOM}-{ZOOM}*{p}"
    elif camera == Camera.pan_left:
        z, x = f"1+{ZOOM}", f"(iw-iw/zoom)*(1-{p})"
    elif camera == Camera.pan_right:
        z, x = f"1+{ZOOM}", f"(iw-iw/zoom)*{p}"
    return (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
        f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={w}x{h}:fps={fps}"
    )


def caption_chunks(
    text: str, seconds: float, words_per_chunk: int
) -> list[tuple[str, float, float]]:
    """Split a sentence into short captions. Screen time is proportional to length."""
    words = text.split()
    chunks = [
        " ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)
    ]
    total = sum(len(c) for c in chunks) or 1
    out, t = [], 0.0
    for c in chunks:
        span = seconds * len(c) / total
        out.append((c, t, t + span))
        t += span
    return out


def resolve_font(cfg: Config) -> Path:
    if cfg.captions.font_file:
        return cfg.captions.font_file
    # fontconfig picks an installed bold sans font, so no font path is hardcoded.
    found = subprocess.run(
        ["fc-match", "--format=%{file}", "sans:bold"], capture_output=True, text=True, check=True
    )
    return Path(found.stdout.strip())


def caption_filters(
    text: str, speech_s: float, index: int, work: Path, cfg: Config, font: Path
) -> list[str]:
    filters = []
    chunks = caption_chunks(text, speech_s, cfg.captions.words_per_chunk)
    for n, (chunk, start, end) in enumerate(chunks):
        # Text goes through a file, which avoids ffmpeg filter escaping rules.
        name = f"caption_{index:02d}_{n:02d}.txt"
        (work / name).write_text(textwrap.fill(chunk, cfg.captions.max_chars_per_line))
        filters.append(
            f"drawtext=fontfile='{font}':textfile={name}:fontsize={cfg.captions.font_size}"
            ":fontcolor=white:borderw=5:bordercolor=black@0.9:line_spacing=10:text_align=C"
            f":x=(w-text_w)/2:y=h*0.72:enable='between(t,{start:.3f},{end:.3f})'"
        )
    return filters


async def render_scene(
    cfg: Config,
    index: int,
    image: Path,
    audio: Path,
    speech_s: float,
    voiceover: str,
    camera: Camera,
    work: Path,
    font: Path,
) -> Path:
    seconds = max(cfg.output.min_scene_s, speech_s + cfg.output.scene_pad_s)
    frames = round(seconds * cfg.output.fps)
    video = ",".join(
        [
            camera_filter(camera, frames, cfg),
            *caption_filters(voiceover, speech_s, index, work, cfg, font),
            "format=yuv420p",
        ]
    )
    out = work / f"scene_{index:02d}.mp4"
    await ffmpeg(
        "-loop", "1", "-framerate", str(cfg.output.fps), "-i", image.name,
        "-i", audio.name,
        "-filter_complex",
        # apad adds silence so audio and video end together.
        f"[0:v]{video}[v];[1:a]aresample=48000,apad[a]",
        "-map", "[v]", "-map", "[a]",
        "-frames:v", str(frames), "-t", f"{frames / cfg.output.fps:.4f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(cfg.output.fps),
        "-c:a", "aac", "-b:a", "160k", "-ac", "2",
        out.name,
        cwd=work,
    )  # fmt: skip
    return out


async def assemble(
    cfg: Config,
    script: Script,
    images: list[Path],
    audio: list[tuple[Path, float]],
    work: Path,
    final: Path,
) -> Path:
    font = resolve_font(cfg)
    gate = asyncio.Semaphore(cfg.concurrency)

    async def one(i: int) -> Path:
        scene = script.scenes[i]
        async with gate:
            return await render_scene(
                cfg, i, images[i], audio[i][0], audio[i][1], scene.voiceover, scene.camera,
                work, font,
            )  # fmt: skip

    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(one(i)) for i in range(len(script.scenes))]
    clips = [t.result() for t in tasks]

    (work / "concat.txt").write_text("".join(f"file '{c.name}'\n" for c in clips))
    await ffmpeg(
        "-f", "concat", "-safe", "0", "-i", "concat.txt",
        "-c:v", "copy",
        # loudnorm brings speech to the platform loudness target (EBU R128, LUFS).
        "-af", f"loudnorm=I={cfg.output.loudness_lufs}:TP=-1.5:LRA=11",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(final.resolve()),
        cwd=work,
    )  # fmt: skip
    return final
