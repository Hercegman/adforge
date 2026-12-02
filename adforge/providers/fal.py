"""fal.ai: hosted image and video models behind one HTTP API.

Uses the queue API: submit a job, poll its status, fetch the result. Slower models
(video) can run for minutes, which a single blocking HTTP request would not survive.
"""

import asyncio
import os
from pathlib import Path

import httpx

from adforge.providers.base import Provider, ProviderError, raise_for_status
from adforge.providers.media import download_image, image_request

QUEUE = "https://queue.fal.run"


class FalProvider(Provider):
    name = "fal"
    env_key = "FAL_KEY"
    transport: httpx.AsyncBaseTransport | None = None  # replaced in tests
    poll_s = 1.0

    def client(self) -> httpx.AsyncClient:
        key = os.environ.get(self.env_key)
        if not key:
            raise ProviderError(f"{self.env_key} is not set (see .env.example)")
        return httpx.AsyncClient(
            headers={"Authorization": f"Key {key}"}, timeout=60, transport=self.transport
        )

    async def run_model(self, client: httpx.AsyncClient, model: str, payload: dict) -> dict:
        resp = await client.post(f"{QUEUE}/{model}", json=payload)
        raise_for_status(resp)
        job = resp.json()
        # Always use the URLs fal returns: building them by hand breaks for
        # models with a sub-path in the id.
        while True:
            status = await client.get(job["status_url"])
            raise_for_status(status)
            state = status.json()
            if state.get("status") == "COMPLETED":
                break
            await asyncio.sleep(self.poll_s)
        # A failed job also ends as COMPLETED, with `error` set.
        if state.get("error"):
            raise ProviderError(f"fal {model}: {state.get('error_type')}: {state['error']}")
        result = await client.get(job["response_url"])
        raise_for_status(result)
        return result.json()


class FalImage(FalProvider):
    async def generate_image(
        self, prompt: str, out: Path, *, reference: Path | None, seed: int | None, scene: int
    ) -> Path:
        model, payload, price_key = image_request(self.cfg.options, prompt, reference, seed)

        async def run() -> tuple[Path, float]:
            async with self.client() as client:
                data = await self.run_model(client, model or self.model, payload)
                await download_image(client, data["images"][0]["url"], out)
            return out, self.price(price_key)

        return await self.call("images", run, estimate_usd=self.price(price_key), scene=scene)
