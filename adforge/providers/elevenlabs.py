"""ElevenLabs text to speech. One request per scene, the reply body is the mp3."""

import os
from pathlib import Path

import httpx

from adforge.providers.base import Provider, ProviderError, raise_for_status

API = "https://api.elevenlabs.io/v1"


class ElevenLabsTTS(Provider):
    name = "elevenlabs"
    transport: httpx.AsyncBaseTransport | None = None  # replaced in tests

    async def synthesize(self, text: str, out: Path, *, scene: int) -> Path:
        key = os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            raise ProviderError("ELEVENLABS_API_KEY is not set (see .env.example)")
        opts = self.cfg.options
        # Billing is per character of input text.
        cost = len(text) / 1000 * self.price("usd_per_1k_chars")

        async def run() -> tuple[Path, float]:
            async with httpx.AsyncClient(timeout=60, transport=self.transport) as client:
                resp = await client.post(
                    f"{API}/text-to-speech/{opts['voice_id']}",
                    params={"output_format": opts.get("output_format", "mp3_44100_128")},
                    headers={"xi-api-key": key},
                    json={"text": text, "model_id": self.model, **opts.get("body", {})},
                )
                raise_for_status(resp)
                out.write_bytes(resp.content)
            return out, cost

        return await self.call("audio", run, estimate_usd=cost, scene=scene)
