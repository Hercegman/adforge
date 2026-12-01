# adforge: agent instructions

Loaded by Claude Code. `AGENTS.md` points here so opencode reads the same file.

## What this is

A portfolio project by hercegman: a pipeline that turns a product brief into
a finished short video ad with no human in the loop (LLM script, image and video
generation, TTS, ffmpeg assembly, VLM quality gate with auto-regeneration).
It exists to show generative and vision model work for AI engineering roles.

Roko's background: system engineer on OTT/IPTV platforms. Strong in Linux,
Docker, Postgres, ffmpeg/HLS, CI/CD. New here: image/video generation APIs,
VLM judges, Next.js/TypeScript. Explain new concepts briefly when they first
appear in the code.

## Start of every session

1. `git pull`
2. Read `docs/STATUS.md`, then the current milestone in `docs/PLAN.md`.
3. Work only on the current milestone unless asked otherwise.

## End of every session

1. Update `docs/STATUS.md`: what was done, the next step, open decisions.
2. Run lint and tests once they exist.
3. Do not commit or push unless Roko asks in that message. He works on two
   laptops, so remind him to push when the session ends with uncommitted work.

## Rules

- Everything in the repo is in English.
- Never use em dashes or en dashes in any text. Use a hyphen, colon or comma.
- Keep documents lean: short sentences, bullets, tables, commands. No filler.
- No hardcoded models, thresholds or prompts in code: `config.yaml` and `prompts/`.
- Secrets live only in `.env`, ignored by git. Keep `.env.example` in sync.
- Never copy data, code, hostnames, IPs or customer names from any employer
  system into this repo. No real brands: invented products or CC0 images only.
- Generated media, datasets and run outputs are never committed.
- Respect the spend cap in config. Never start a batch with image-to-video
  without telling Roko the estimated cost first.
- Git identity is local to the repo:
  `git config user.name Hercegman`
  `git config user.email 115350479+Hercegman@users.noreply.github.com`
  Set it on every new clone before the first commit.
