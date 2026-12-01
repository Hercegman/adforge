# Status

Read this first on any machine. Update it at the end of every work session.

## Now

Plan only. No code yet.

## Next: Milestone 1 (one brief -> one mp4, no QA)

1. Verify current model names and prices on Fal and Replicate (image, image-to-video,
   TTS, VLM). Write the shortlist into `config.yaml`.
2. Scaffold: `pyproject.toml` (Python 3.12, ruff, pytest), `adforge/` package,
   `docker-compose.yml` (Postgres, Redis), `.env` from `.env.example`.
3. Provider base class with retry, timeout and cost logging. One provider per step.
4. Stages: script, images, audio, assemble (Ken Burns only, no image-to-video yet).
5. `adforge run briefs/example.yaml` produces `out/<run_id>/final.mp4` and a cost line.

## Needs Roko

- Fal API key, Replicate API key, VLM key (Anthropic or Gemini), TTS key if not Fal.
- Spend limit on each provider account.

## Open decisions

- TTS provider: ElevenLabs vs a Fal-hosted model.
- VLM judge: Claude vs Gemini as primary.
