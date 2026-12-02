from pathlib import Path

from adforge.models import Brief, Verdict
from adforge.stages.images import generate_scene_image

BRIEF = Brief(product_name="Lumio Flask", facts=["Cold for 24 hours."], seed=10)


class StubImages:
    def __init__(self):
        self.prompts, self.seeds = [], []

    async def generate_image(self, prompt, out, *, reference, seed, scene):
        self.prompts.append(prompt)
        self.seeds.append(seed)
        Path(out).write_bytes(b"img")
        return out


class StubJudge:
    def __init__(self, scores):
        self.scores = iter(scores)

    async def judge_image(self, image, system, user, *, reference, scene):
        score = next(self.scores)
        return Verdict(score=score, defects=[] if score >= 0.7 else ["cap is blue"])


async def run(cfg, tmp_path, judge):
    images = StubImages()
    result = await generate_scene_image(
        cfg, images, judge, BRIEF, 0, "flask on a desk", tmp_path, None
    )
    return images, result


async def test_pass_on_first_try_makes_one_image(cfg, tmp_path):
    images, result = await run(cfg, tmp_path, StubJudge([0.9]))
    assert len(images.prompts) == 1
    assert result.passed and result.regenerations == 0
    assert result.summary()["passed_first_try"]


async def test_failed_image_is_regenerated_with_the_judges_feedback(cfg, tmp_path):
    images, result = await run(cfg, tmp_path, StubJudge([0.4, 0.8]))
    assert len(images.prompts) == 2
    assert "cap is blue" not in images.prompts[0]
    assert "Avoid these problems: cap is blue." in images.prompts[1]
    assert images.seeds[0] != images.seeds[1]
    assert result.passed and result.regenerations == 1
    assert not result.summary()["passed_first_try"]
    assert result.path.name == "scene_00_try1.png"


async def test_all_attempts_fail_keeps_best_and_flags_scene(cfg, tmp_path):
    cfg.image_qa.max_regenerations = 2
    images, result = await run(cfg, tmp_path, StubJudge([0.3, 0.6, 0.5]))
    assert len(images.prompts) == 3
    assert not result.passed
    assert result.path.name == "scene_00_try1.png"


async def test_without_judge_there_is_no_loop(cfg, tmp_path):
    images, result = await run(cfg, tmp_path, None)
    assert len(images.prompts) == 1 and result.passed and result.verdicts == []
