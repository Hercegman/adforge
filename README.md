# adforge

Product brief in, finished short video ad out, no human in the loop.

```
brief -> script (LLM, strict JSON) -> images -> VLM quality gate (regenerate on fail)
      -> voiceover (TTS) -> ffmpeg assembly (9:16, captions, -14 LUFS) -> mp4 + run report
```

Status: milestone 1 and the core of milestone 2 work end to end on offline providers.
Real providers are written and tested against a fake HTTP server, not yet run with real keys.
No published numbers yet. See `docs/STATUS.md` and `docs/PLAN.md`.

## Quick start

Needs `uv` and `ffmpeg`.

```
uv sync
uv run adforge run briefs/example.yaml --fake     # offline: no keys, no cost
uv run adforge batch briefs --fake                # all briefs in parallel, one report
uv run pytest -q
```

With real providers:

```
cp .env.example .env      # fill in the keys
# set audio.options.voice_id in config.yaml
uv run adforge run briefs/example.yaml
```

Output lands in `out/<run_id>/`: `final.mp4`, `script.json`, `report.json`
(cost, seconds and retries per stage, QA verdicts per scene).

## How it is built

| Part | Where | What it does |
|---|---|---|
| Config | `config.yaml`, `prompts/` | Models, prices, thresholds, prompts. Nothing hardcoded |
| Provider layer | `adforge/providers/base.py` | Timeout, backoff with jitter, fallback chain, circuit breaker, cost ledger |
| Spend cap | `adforge/costs.py` | One budget per run or batch. A call that would cross it is not made |
| Quality gate | `adforge/stages/images.py` | VLM judge scores each image, failed ones are regenerated with the defects in the prompt |
| Assembly | `adforge/stages/assemble.py` | Ken Burns camera moves, burned captions, loudness normalisation |
| Batch | `adforge batch` | Briefs in parallel, cost and pass rates per video |

Providers: Claude (script, judge), fal with Replicate as fallback (images), ElevenLabs (voice).

All products in this repo are invented. No real brands.
