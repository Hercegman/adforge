# Status

Read this first on any machine. Update it at the end of every work session.

## Now

Milestone 1 done on offline providers. Milestone 2 code done, not yet proven with real keys.

- `adforge run briefs/example.yaml --fake` gives `out/<run_id>/final.mp4` (1080x1920, h264,
  captions, -14 LUFS) and `report.json`. About 10 s per video on the laptop.
- `adforge batch briefs --fake` runs all briefs in parallel under one spend cap and
  writes `batch_report.json`.
- Image QA loop: judge, regenerate with defects in the prompt, keep best, flag for human.
- Provider layer: timeout, backoff, fallback chain, circuit breaker, cost ledger.
- Real providers written: Claude (script, judge), fal and Replicate (images), ElevenLabs (TTS).
  Tested against a fake HTTP server only. No real API call has been made yet.
- 41 tests, ruff clean. CI workflow in `.github/workflows/ci.yml`, not yet run on GitHub.

## Next

1. First real run (needs keys, see below): `uv run adforge run briefs/example.yaml`.
   Expected cost under $0.15. Fix whatever the real APIs answer differently.
2. Check on that run: fal accepts a data URI as `image_url` for Kontext (unverified),
   `portrait_16_9` size and real price per image for schnell, ElevenLabs voice quality.
3. Add a CC0 product photo to one brief and run with `reference_image`.
4. Write 20 briefs, run the batch, put the numbers in README. This closes milestone 2.
5. Then milestone 3: judge eval on 50 labelled images, video QA, final QA, bakeoff.

## Needs Roko

- Keys in `.env`: `FAL_KEY`, `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`.
  `REPLICATE_API_TOKEN` only for the fallback.
- `audio.options.voice_id` in `config.yaml` (pick a voice in the ElevenLabs library).
- A spend limit on each provider account.

## Open decisions

- Judge model: `claude-opus-5-5` now. Cheaper options to compare in the bakeoff:
  `claude-haiku-5-5`, `gemini-2.5-flash-lite`.
- TTS: ElevenLabs `eleven_flash_v2_5` ($0.04 per 1k chars) now. `eleven_v4` is $0.08.
- Reference model: Kontext now, because FLUX 3 edit has no seed input.
- Image-to-video shortlist for milestone 3 (5 s clip): Wan 2.2 turbo on fal ($0.10 at 720p)
  for development, Kling v3 standard with audio off ($0.42) for quality.
- Postgres, Redis, FastAPI and the worker are not built. Reports are JSON files for now.
  `docker-compose.yml` is ready for when the database comes in.
- Music bed and the idempotency cache (rerun only missing work) are not built.
