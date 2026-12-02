"""Stage 2: one image per scene, in parallel, each behind a quality gate.

Quality gate: a VLM judge scores every image. A failed image is generated again
with the judge's complaints added to the prompt, up to `max_regenerations` times.
If no attempt passes, the best one is kept and the scene is flagged for a human.
"""

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from adforge.config import Config
from adforge.models import Brief, Script, Verdict
from adforge.providers.base import ImageProvider, JudgeProvider


@dataclass
class SceneImage:
    path: Path
    passed: bool
    verdicts: list[Verdict] = field(default_factory=list)

    @property
    def regenerations(self) -> int:
        return max(0, len(self.verdicts) - 1)

    def summary(self) -> dict:
        return {
            "passed": self.passed,
            "passed_first_try": bool(self.verdicts) and self.passed and len(self.verdicts) == 1,
            "regenerations": self.regenerations,
            "attempts": [v.model_dump() for v in self.verdicts],
        }


def render_judge_prompt(cfg: Config, brief: Brief, visual_prompt: str) -> tuple[str, str]:
    text = (cfg.root / cfg.image_qa.prompt).read_text()
    system, _, user = text.partition("\n---\n")
    return system.strip(), user.strip().format(
        product_name=brief.product_name, visual_prompt=visual_prompt
    )


async def generate_scene_image(
    cfg: Config,
    provider: ImageProvider,
    judge: JudgeProvider | None,
    brief: Brief,
    index: int,
    visual_prompt: str,
    work: Path,
    reference: Path | None,
) -> SceneImage:
    # The fixed style block from config goes on every prompt for consistency.
    base_prompt = f"{visual_prompt}. {cfg.style}".strip()
    attempts = 1 + (cfg.image_qa.max_regenerations if judge else 0)
    best: tuple[float, Path] | None = None
    verdicts: list[Verdict] = []
    feedback: list[str] = []

    for attempt in range(attempts):
        prompt = base_prompt
        if feedback:
            prompt += " Avoid these problems: " + "; ".join(feedback) + "."
        # One seed per brief keeps the look stable. A retry needs a new seed,
        # otherwise the model would return the same image again.
        seed = None if brief.seed is None else brief.seed + index + 1000 * attempt
        path = await provider.generate_image(
            prompt,
            work / f"scene_{index:02d}_try{attempt}.png",
            reference=reference,
            seed=seed,
            scene=index,
        )
        if judge is None:
            return SceneImage(path, passed=True)

        system, user = render_judge_prompt(cfg, brief, visual_prompt)
        verdict = await judge.judge_image(path, system, user, reference=reference, scene=index)
        verdicts.append(verdict)
        if best is None or verdict.score > best[0]:
            best = (verdict.score, path)
        if verdict.score >= cfg.image_qa.pass_score:
            return SceneImage(path, passed=True, verdicts=verdicts)
        feedback = verdict.defects

    assert best is not None
    return SceneImage(best[1], passed=False, verdicts=verdicts)


async def generate_images(
    cfg: Config,
    provider: ImageProvider,
    judge: JudgeProvider | None,
    brief: Brief,
    script: Script,
    work: Path,
    reference: Path | None,
) -> list[SceneImage]:
    # A semaphore caps how many scenes are in flight, to stay under rate limits.
    gate = asyncio.Semaphore(cfg.concurrency)

    async def one(i: int, visual_prompt: str) -> SceneImage:
        async with gate:
            return await generate_scene_image(
                cfg, provider, judge, brief, i, visual_prompt, work, reference
            )

    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(one(i, s.visual_prompt)) for i, s in enumerate(script.scenes)]
    return [t.result() for t in tasks]
