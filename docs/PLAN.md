# adforge: plan

Goal: a small public pipeline that turns a product brief into a finished short
video ad with no human in the loop, and proves it with numbers: cost per video,
time per video, QA pass rate, regenerations per video.

Portfolio project. Public repo `Hercegman/adforge`.
No employer data. No real brands: products are invented or CC0 images.

## 1. What it does

```
brief (product name, reference image, 2-3 facts, target platform)
  -> script      LLM, strict JSON: 4-6 scenes {visual_prompt, voiceover, seconds, camera}
  -> images      text-to-image per scene, conditioned on the product reference image
  -> image QA    VLM judge vs prompt + reference -> pass / fail + reasons
                 fail -> regenerate with the reasons added to the prompt (max N)
  -> video       image-to-video for 1-3 hero scenes, Ken Burns (ffmpeg) for the rest
  -> video QA    sample frames (start, middle, end) -> VLM judge (warping, product drift, artefacts)
  -> audio       TTS voiceover per scene, measured duration drives scene length
  -> assembly    ffmpeg: 9:16 1080x1920, burned captions, music bed ducked under VO, loudness -14 LUFS
  -> final QA    duration, black frames, silence, loudness, caption overflow (ffprobe/ffmpeg, no model)
  -> output      mp4 + run report (cost, time, retries, QA verdicts)
```

## 2. Hard parts and how each is shown

| Hard part | How adforge shows it |
|---|---|
| Consistency over hundreds of generations | Product reference image on every call, fixed style block in config, seed per brief, VLM checks product vs reference |
| Retries and fallbacks | Provider layer: timeout, exp backoff + jitter, fallback chain per capability (e.g. Fal -> Replicate), circuit breaker on repeated 5xx |
| Parallel generation | asyncio, semaphore per provider (rate limits), batch of 20 briefs runs in parallel |
| Cost and time per unit | Every call writes provider, model, seconds, cost to `stage_runs`. Report per video and per batch |
| Automated QA with VLMs | Judge prompt returns JSON {pass, score, defects[]}. Judge itself evaluated: precision/recall on 50 hand-labelled images |
| Swap models in days | Models only in `config.yaml`. `adforge bakeoff` runs the same 10 briefs on two models, prints QA pass rate, cost, latency |
| Code that survives 10x | Idempotent stages keyed by (input hash, stage, config hash): rerun after crash does only missing work |

## 3. Stack

- Python 3.12, FastAPI (submit brief, get status), worker with arq on Redis.
- Postgres: `briefs`, `runs`, `stage_runs`, `artifacts`, `qa_verdicts`.
- Storage: local volume, S3 interface (same as Ada).
- Providers (verify current names and prices on day 1): Fal and Replicate for image
  (Flux family, Kontext style reference editing) and image-to-video (Kling, Wan, LTX
  shortlist); TTS via ElevenLabs or a Fal TTS model; VLM judge via Claude or Gemini
  vision, one open model as second option (Qwen-VL on Replicate).
- ffmpeg for everything after generation.
- Small Next.js page: list of runs, video player, QA verdicts per scene, "approve / reject"
  button. Covers the Next.js/TypeScript gap, nothing more.
- Docker Compose, GitHub Actions: lint, unit tests with mocked providers, one smoke run
  on a fake provider.

## 4. Milestones

| # | When | Done when |
|---|---|---|
| 1 | Weekend 1 | One brief -> one mp4 end to end, single provider per step, no QA. Cost logged |
| 2 | Weekend 2 | Image QA loop with regeneration, retries + fallback chain, batch of 20 briefs in parallel, run report |
| 3 | Week after, evenings | Judge eval on 50 labelled images, video QA on frames, final QA checks, bakeoff command with one comparison table in README |
| 4 | Then | Next.js review page, 60 s demo video, README with numbers. Repo public |

Milestone 2 is the minimum before the repo link is shared.
Milestone 3 is what makes it stand out.

## 5. README numbers to publish

- Batch of 20 briefs: total cost, cost per video, wall time, time per video.
- First-try QA pass rate, average regenerations per video, % of videos needing a human.
- Judge quality: precision and recall vs hand labels.
- Bakeoff: model A vs model B, pass rate, cost, latency.
- Failures injected (provider timeout, 500, invalid JSON) and how the run recovered.

## 6. Budget

API spend target under 50 EUR for the whole project. Video generation is the
expensive part: keep clips at 5 s, max 3 per video, develop on images + Ken Burns
and turn on image-to-video only for batch runs. Hard spend cap in config, the run
stops before it is crossed.

## 7. Layout

```
adforge/
  adforge/
    providers/   base.py (retry, fallback, breaker, cost), fal.py, replicate.py, tts.py, vlm.py
    stages/      script.py, images.py, image_qa.py, video.py, video_qa.py, audio.py, assemble.py, final_qa.py
    pipeline.py  stage graph, idempotency cache
    api.py       FastAPI
    worker.py    arq jobs
    cli.py       run, batch, bakeoff, report
  config.yaml    models, thresholds, prompt versions, spend cap
  prompts/       versioned prompt files
  evals/         labelled images, judge eval script
  web/           Next.js review page
  tests/
```

## 8. Not in scope

Billing, auth, multi-tenancy (Ada already shows tenancy with RLS), ComfyUI/self-hosted
GPU (no GPU on either laptop; mention RunPod as the path in README), music generation.
