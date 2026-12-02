import pytest

from adforge.costs import Ledger
from adforge.models import Brief, Camera, Scene, Script
from adforge.providers.base import ProviderError
from adforge.stages.assemble import camera_filter, caption_chunks
from adforge.stages.script import render_prompt, write_script

BRIEF = Brief(product_name="Lumio Flask", facts=["Cold for 24 hours.", "Recycled steel."])


def test_prompt_contains_brief_and_limits(cfg):
    system, user = render_prompt(cfg, BRIEF)
    assert "Lumio Flask" in user and "- Recycled steel." in user
    assert f"{cfg.script.min_scenes} to {cfg.script.max_scenes} scenes" in system
    assert "{" not in system + user


async def test_script_with_wrong_scene_count_is_rejected(cfg):
    class OneScene:
        async def write_script(self, brief, system, user):
            scene = Scene(visual_prompt="x", voiceover="y", seconds=3, camera=Camera.static)
            return Script(title="t", scenes=[scene])

    with pytest.raises(ProviderError, match="1 scenes"):
        await write_script(cfg, OneScene(), BRIEF)


async def test_fake_script_fits_limits(cfg):
    from adforge.providers.registry import build_providers

    script = await write_script(cfg, build_providers(cfg, Ledger(1)).script, BRIEF)
    assert cfg.script.min_scenes <= len(script.scenes) <= cfg.script.max_scenes


def test_caption_chunks_cover_the_speech_without_gaps():
    chunks = caption_chunks("one two three four five six seven", 3.0, 3)
    assert [c[0] for c in chunks] == ["one two three", "four five six", "seven"]
    assert chunks[0][1] == 0.0
    assert chunks[-1][2] == pytest.approx(3.0)
    for (_, _, end), (_, start, _) in zip(chunks, chunks[1:], strict=False):
        assert end == pytest.approx(start)


@pytest.mark.parametrize("camera", list(Camera))
def test_camera_filter_outputs_target_size(cfg, camera):
    f = camera_filter(camera, 90, cfg)
    assert f"s={cfg.output.width}x{cfg.output.height}" in f
    assert f"fps={cfg.output.fps}" in f
