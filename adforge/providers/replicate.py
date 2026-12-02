"""Replicate: second host for the same model families. Fallback for fal."""

import asyncio
import os
from pathlib import Path

import httpx

from adforge.providers.base import Provider, ProviderError, raise_for_status
from adforge.providers.media import download_image, image_request

API = "https://api.replicate.com/v1"


class ReplicateProvider(Provider):
    name = "replicate"
    transport: httpx.AsyncBaseTransport | None = None  # replaced in tests
    poll_s = 1.0

    def client(self) -> httpx.AsyncClient:
        token = os.environ.get("REPLICATE_API_TOKEN")
        if not token:
            raise ProviderError("REPLICATE_API_TOKEN is not set (see .env.example)")
        return httpx.AsyncClient(
            headers={"Authorization": f"Bearer {token}"}, timeout=90, transport=self.transport
        )

    async def run_model(self, client: httpx.AsyncClient, model: str, payload: dict) -> str:
        """Returns the URL of the first output file."""
        # `Prefer: wait` holds the request open up to 60 s. If the model is not
        # done by then, the prediction comes back unfinished and is polled.
        resp = await client.post(
            f"{API}/models/{model}/predictions", json={"input": payload}, headers={"Prefer": "wait"}
        )
        raise_for_status(resp)
        pred = resp.json()
        while pred["status"] in ("starting", "processing"):
            await asyncio.sleep(self.poll_s)
            resp = await client.get(pred["urls"]["get"])
            raise_for_status(resp)
            pred = resp.json()
        if pred["status"] != "succeeded":
            raise ProviderError(f"replicate {model}: {pred['status']}: {pred.get('error')}")
        output = pred["output"]
        # Some models return one URL, others a list of URLs.
        return output[0] if isinstance(output, list) else output


class ReplicateImage(ReplicateProvider):
    async def generate_image(
        self, prompt: str, out: Path, *, reference: Path | None, seed: int | None, scene: int
    ) -> Path:
        model, payload, price_key = image_request(self.cfg.options, prompt, reference, seed)

        async def run() -> tuple[Path, float]:
            async with self.client() as client:
                url = await self.run_model(client, model or self.model, payload)
                await download_image(client, url, out)
            return out, self.price(price_key)

        return await self.call("images", run, estimate_usd=self.price(price_key), scene=scene)
