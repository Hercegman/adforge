import pytest

from adforge.ffmpeg import probe
from adforge.pipeline import read_report, run_brief
from tests.conftest import ROOT


@pytest.mark.ffmpeg
async def test_brief_to_mp4_offline(cfg, tmp_path):
    result = await run_brief(cfg, ROOT / "briefs" / "example.yaml", tmp_path)

    info = await probe(result.final)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert (video["width"], video["height"]) == (cfg.output.width, cfg.output.height)
    assert video["codec_name"] == "h264" and audio["codec_name"] == "aac"
    assert result.video_seconds > 5

    report = read_report(result.out_dir / "report.json")
    assert report["status"] == "ok"
    assert report["total_cost_usd"] == 0
    qa = report["image_qa"]
    assert len(qa["scenes"]) == report["scenes"]
    assert report["stages"]["images"]["calls"] == report["scenes"] + qa["regenerations"]
    assert report["stages"]["image_qa"]["calls"] == report["stages"]["images"]["calls"]
    assert report["stages"]["audio"]["calls"] == report["scenes"]
    assert (result.out_dir / "script.json").is_file()


@pytest.mark.ffmpeg
async def test_report_is_written_when_a_stage_fails(cfg, tmp_path):
    cfg.script.min_scenes = 99
    from adforge.providers.base import ProviderError

    with pytest.raises(ProviderError):
        await run_brief(cfg, ROOT / "briefs" / "example.yaml", tmp_path)
    report = read_report(next(tmp_path.glob("*/report.json")))
    assert report["status"] == "failed"


@pytest.mark.ffmpeg
async def test_batch_shares_one_report(cfg, tmp_path):
    from adforge.pipeline import run_batch

    briefs = sorted((ROOT / "briefs").glob("*.yaml"))
    report = await run_batch(cfg, briefs, tmp_path, parallel=2)
    assert report["videos"] == report["ok"] == len(briefs)
    assert report["total_cost_usd"] == 0
    assert 0 <= report["first_try_pass_rate"] <= 1
    assert {r["brief"] for r in report["runs"]} == {b.name for b in briefs}
