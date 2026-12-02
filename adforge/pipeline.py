"""Runs the stages in order for one brief and writes the run report."""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

from adforge.config import Config
from adforge.costs import Budget, Ledger, SpendCapExceeded
from adforge.ffmpeg import duration
from adforge.models import Brief
from adforge.providers.base import ProviderError
from adforge.providers.registry import build_providers
from adforge.stages.assemble import assemble
from adforge.stages.audio import generate_audio
from adforge.stages.images import SceneImage, generate_images
from adforge.stages.script import write_script


@dataclass
class RunResult:
    run_id: str
    out_dir: Path
    final: Path
    seconds: float
    video_seconds: float
    cost_usd: float


def load_brief(path: Path) -> tuple[Brief, Path | None]:
    brief = Brief.model_validate(yaml.safe_load(path.read_text()))
    reference = None
    if brief.reference_image:
        reference = (path.parent / brief.reference_image).resolve()
        if not reference.is_file():
            raise FileNotFoundError(f"reference image not found: {reference}")
    return brief, reference


def qa_summary(images: list[SceneImage]) -> dict:
    n = len(images)
    return {
        "first_try_pass_rate": round(sum(i.summary()["passed_first_try"] for i in images) / n, 3),
        "regenerations": sum(i.regenerations for i in images),
        # A scene that failed every attempt ships with its best image and a flag.
        "needs_human": any(not i.passed for i in images),
        "scenes": [i.summary() for i in images],
    }


def new_run_id(brief: Brief) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha256(brief.model_dump_json().encode()).hexdigest()[:6]
    return f"{stamp}-{digest}"


async def run_brief(
    cfg: Config, brief_path: Path, out_root: Path, budget: Budget | None = None
) -> RunResult:
    brief, reference = load_brief(brief_path)
    run_id = f"{new_run_id(brief)}-{brief_path.stem}"
    out_dir = out_root / run_id
    work = out_dir / "work"
    work.mkdir(parents=True)

    ledger = Ledger(budget or Budget(cfg.spend_cap_usd))
    providers = build_providers(cfg, ledger)
    report = out_dir / "report.json"
    meta = {"run_id": run_id, "brief": str(brief_path), "status": "failed"}
    started = time.monotonic()
    try:
        script = await write_script(cfg, providers.script, brief)
        (out_dir / "script.json").write_text(script.model_dump_json(indent=2))

        images = await generate_images(
            cfg, providers.images, providers.judge, brief, script, work, reference
        )
        meta["image_qa"] = qa_summary(images) if providers.judge else None
        audio = await generate_audio(cfg, providers.audio, script, work)

        t0 = time.monotonic()
        paths = [img.path for img in images]
        final = await assemble(cfg, script, paths, audio, work, out_dir / "final.mp4")
        meta["assemble_seconds"] = round(time.monotonic() - t0, 3)
        meta["video_seconds"] = round(await duration(final), 3)
        meta["scenes"] = len(script.scenes)
        meta["status"] = "ok"
    finally:
        # The report is written on failure too, so spent money is always visible.
        meta["wall_seconds"] = round(time.monotonic() - started, 3)
        ledger.write(report, meta)

    return RunResult(
        run_id=run_id,
        out_dir=out_dir,
        final=final,
        seconds=meta["wall_seconds"],
        video_seconds=meta["video_seconds"],
        cost_usd=ledger.total_usd,
    )


def read_report(path: Path) -> dict:
    return json.loads(path.read_text())


async def run_batch(cfg: Config, briefs: list[Path], out_root: Path, parallel: int) -> dict:
    """Run many briefs at once under one shared spend cap. One failed brief does
    not stop the others. Writes `batch_report.json` and returns it."""
    budget = Budget(cfg.spend_cap_usd)
    gate = asyncio.Semaphore(parallel)
    batch_dir = out_root / f"batch-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
    batch_dir.mkdir(parents=True)
    started = time.monotonic()

    async def one(path: Path) -> dict:
        async with gate:
            try:
                await run_brief(cfg, path, batch_dir, budget)
                error = None
            except (ProviderError, SpendCapExceeded) as exc:
                error = str(exc)
        # The run report exists for failed runs too, so read cost from there.
        report = read_report(next(batch_dir.glob(f"*-{path.stem}/report.json")))
        qa = report.get("image_qa") or {}
        return {
            "brief": path.name,
            "run_id": report["run_id"],
            "status": report["status"],
            "error": error,
            "cost_usd": report["total_cost_usd"],
            "wall_seconds": report["wall_seconds"],
            "video_seconds": report.get("video_seconds"),
            "first_try_pass_rate": qa.get("first_try_pass_rate"),
            "regenerations": qa.get("regenerations"),
            "needs_human": qa.get("needs_human"),
        }

    rows = await asyncio.gather(*(one(p) for p in briefs))
    ok = [r for r in rows if r["status"] == "ok"]
    judged = [r for r in ok if r["first_try_pass_rate"] is not None]

    def mean(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 4) if values else None

    report = {
        "videos": len(rows),
        "ok": len(ok),
        "failed": len(rows) - len(ok),
        "wall_seconds": round(time.monotonic() - started, 1),
        "total_cost_usd": round(budget.spent_usd, 4),
        "cost_per_video_usd": mean([r["cost_usd"] for r in ok]),
        "seconds_per_video": mean([r["wall_seconds"] for r in ok]),
        "first_try_pass_rate": mean([r["first_try_pass_rate"] for r in judged]),
        "regenerations_per_video": mean([r["regenerations"] for r in judged]),
        "needs_human_rate": mean([float(r["needs_human"]) for r in judged]),
        "runs": rows,
    }
    (batch_dir / "batch_report.json").write_text(json.dumps(report, indent=2))
    report["dir"] = str(batch_dir)
    return report
