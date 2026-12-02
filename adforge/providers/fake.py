"""Offline providers: no network, no keys, zero cost.

They produce real files (PNG, MP3), so the rest of the pipeline, ffmpeg assembly
included, runs for real. Used by tests, CI and `adforge run --fake`.
"""

import hashlib
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw

from adforge.ffmpeg import ffmpeg
from adforge.models import Brief, Camera, Scene, Script, Verdict
from adforge.providers.base import Provider

WORDS_PER_SECOND = 2.6


class FakeScript(Provider):
    name = "fake"

    async def write_script(self, brief: Brief, system: str, user: str) -> Script:
        async def run() -> tuple[Script, float]:
            lines = [
                f"Meet {brief.product_name}.",
                *brief.facts,
                f"Try {brief.product_name} today.",
            ]
            cameras = list(Camera)
            scenes = [
                Scene(
                    visual_prompt=f"{brief.product_name}, scene {i + 1}: {line}",
                    voiceover=line,
                    seconds=3,
                    camera=cameras[i % len(cameras)],
                )
                for i, line in enumerate(lines)
            ]
            return Script(title=f"{brief.product_name} ad", scenes=scenes), 0.0

        return await self.call("script", run)


class FakeImage(Provider):
    name = "fake"

    async def generate_image(
        self, prompt: str, out: Path, *, reference: Path | None, seed: int | None, scene: int
    ) -> Path:
        async def run() -> tuple[Path, float]:
            # Colour derived from the prompt: same prompt, same picture.
            h = hashlib.sha256(f"{seed}:{prompt}".encode()).digest()
            top, bottom = (h[0], h[1], h[2]), (h[3] // 2, h[4] // 2, h[5] // 2)
            w, hgt = 1080, 1920
            img = Image.new("RGB", (w, hgt))
            draw = ImageDraw.Draw(img)
            for y in range(0, hgt, 8):
                t = y / hgt
                colour = tuple(int(a + (b - a) * t) for a, b in zip(top, bottom, strict=True))
                draw.rectangle([0, y, w, y + 8], fill=colour)
            # Shapes give the camera move something visible to slide over.
            for i in range(6):
                x, y, r = h[6 + i] * 4, h[12 + i] * 7, 60 + h[18 + i]
                draw.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255), width=6)
            draw.multiline_text(
                (60, 120),
                f"FAKE IMAGE {scene}\n" + textwrap.fill(prompt, 40),
                fill="white",
                font_size=40,
            )
            img.save(out)
            return out, 0.0

        return await self.call("images", run, scene=scene)


class FakeTTS(Provider):
    name = "fake"

    async def synthesize(self, text: str, out: Path, *, scene: int) -> Path:
        async def run() -> tuple[Path, float]:
            # A quiet tone as long as the sentence would take to speak.
            seconds = max(1.0, len(text.split()) / WORDS_PER_SECOND)
            await ffmpeg(
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=220:duration={seconds:.2f}",
                "-af",
                "volume=0.2",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(out),
            )
            return out, 0.0

        return await self.call("audio", run, scene=scene)


class FakeJudge(Provider):
    name = "fake"

    async def judge_image(
        self, image: Path, system: str, user: str, *, reference: Path | None, scene: int
    ) -> Verdict:
        async def run() -> tuple[Verdict, float]:
            # Score derived from the image bytes: stable, and about one image in
            # four fails, so the regeneration loop is exercised offline too.
            h = hashlib.sha256(image.read_bytes()).digest()[0]
            score = round(0.6 + 0.4 * h / 255, 2)
            defects = [] if score >= 0.7 else ["fake defect: product partly out of frame"]
            return Verdict(score=score, defects=defects), 0.0

        return await self.call("image_qa", run, scene=scene)
