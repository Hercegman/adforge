"""Helpers shared by the HTTP providers: sending a reference image, saving results."""

import base64
import io
from pathlib import Path

import httpx
from PIL import Image

from adforge.providers.base import raise_for_status


def reference_data_uri(path: Path, max_side: int = 1024) -> str:
    """Local image -> `data:image/jpeg;base64,...` string.

    Hosted models take input images as a URL. A data URI packs the file into the
    URL itself, so no upload step is needed. Downscaled to keep the request small.
    """
    img = Image.open(path).convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


async def download_image(client: httpx.AsyncClient, url: str, out: Path) -> Path:
    """Result URLs expire (Replicate: one hour), so files are fetched right away.
    Re-encoded to PNG because providers return jpeg, png or webp."""
    resp = await client.get(url, follow_redirects=True)
    raise_for_status(resp)
    Image.open(io.BytesIO(resp.content)).convert("RGB").save(out, "PNG")
    return out


def image_request(options: dict, prompt: str, reference: Path | None, seed: int | None):
    """Build (model override, input, price key) for an image call from config.

    Text-to-image and reference-conditioned generation are different models with
    different field names, so config carries both. `options.reference` is used
    when the brief has a product photo.
    """
    ref = options.get("reference") if reference else None
    block = ref or options
    payload = {"prompt": prompt, **block.get("input", {})}
    if seed is not None and block.get("seed_field"):
        payload[block["seed_field"]] = seed
    if ref:
        uri = reference_data_uri(reference)
        payload[ref["field"]] = [uri] if ref.get("as_list") else uri
    return (ref or {}).get("model"), payload, "usd_per_image_reference" if ref else "usd_per_image"
