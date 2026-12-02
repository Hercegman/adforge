"""Command line entry point: `adforge run briefs/example.yaml`."""

import asyncio
from pathlib import Path

import typer
from dotenv import load_dotenv

from adforge.config import load_config
from adforge.costs import SpendCapExceeded
from adforge.pipeline import run_batch, run_brief
from adforge.providers.base import ProviderError

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Product brief in, short video ad out."""


@app.command()
def run(
    brief: Path = typer.Argument(..., exists=True, dir_okay=False, help="Brief YAML file."),
    config: Path = typer.Option(Path("config.yaml"), exists=True, dir_okay=False),
    out: Path = typer.Option(Path("out"), help="Output root. One folder per run."),
    fake: bool = typer.Option(False, help="Offline providers: no keys, no cost."),
) -> None:
    """Turn one brief into one mp4."""
    load_dotenv()
    cfg = load_config(config)
    if fake:
        cfg.use_fake_providers()
    try:
        result = asyncio.run(run_brief(cfg, brief, out))
    except (ProviderError, SpendCapExceeded) as exc:
        typer.secho(f"run failed: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc
    typer.echo(result.final)
    typer.echo(
        f"cost ${result.cost_usd:.4f} | wall {result.seconds:.1f}s | "
        f"video {result.video_seconds:.1f}s | report {result.out_dir / 'report.json'}"
    )


@app.command()
def batch(
    briefs: Path = typer.Argument(..., exists=True, file_okay=False, help="Folder of brief YAMLs."),
    config: Path = typer.Option(Path("config.yaml"), exists=True, dir_okay=False),
    out: Path = typer.Option(Path("out"), help="Output root. One folder per batch."),
    parallel: int = typer.Option(4, help="Videos in flight at once."),
    fake: bool = typer.Option(False, help="Offline providers: no keys, no cost."),
) -> None:
    """Run every brief in a folder in parallel under one spend cap."""
    load_dotenv()
    cfg = load_config(config)
    if fake:
        cfg.use_fake_providers()
    files = sorted(briefs.glob("*.yaml"))
    if not files:
        typer.secho(f"no .yaml briefs in {briefs}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    report = asyncio.run(run_batch(cfg, files, out, parallel))

    typer.echo(f"{'brief':<28}{'status':<8}{'cost $':>8}{'wall s':>8}{'regen':>7}  note")
    for r in report["runs"]:
        note = r["error"] or ("needs human" if r["needs_human"] else "")
        regen = "-" if r["regenerations"] is None else r["regenerations"]
        typer.echo(
            f"{r['brief']:<28}{r['status']:<8}{r['cost_usd']:>8.4f}{r['wall_seconds']:>8.1f}"
            f"{regen:>7}  {note[:80]}"
        )
    per_video = f"${report['cost_per_video_usd'] or 0:.4f}, {report['seconds_per_video'] or 0:.1f}s"
    typer.echo(
        f"\n{report['ok']}/{report['videos']} ok | total ${report['total_cost_usd']:.4f} | "
        f"per video {per_video} | wall {report['wall_seconds']}s | "
        f"first try pass {report['first_try_pass_rate']} | "
        f"regenerations per video {report['regenerations_per_video']}"
    )
    typer.echo(f"report {report['dir']}/batch_report.json")
    if report["failed"]:
        raise typer.Exit(1)
