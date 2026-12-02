"""Real provider classes against a fake HTTP server (httpx.MockTransport)."""

import io
import json

import httpx
import pytest
from PIL import Image

from adforge.config import RetryCfg, StageCfg
from adforge.costs import Ledger
from adforge.providers.base import ProviderError
from adforge.providers.elevenlabs import ElevenLabsTTS
from adforge.providers.fal import FalImage
from adforge.providers.replicate import ReplicateImage

RETRY = RetryCfg(attempts=3, timeout_s=5, base_delay_s=0)


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (9, 16), "red").save(buf, "JPEG")
    return buf.getvalue()


def image_cfg(provider: str, field: str) -> StageCfg:
    return StageCfg(
        provider=provider,
        model="owner/text-model",
        options={
            "input": {"output_format": "png"},
            "seed_field": "seed",
            "reference": {"model": "owner/edit-model", "field": field, "seed_field": "seed"},
        },
        prices={"usd_per_image": 0.003, "usd_per_image_reference": 0.04},
    )


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    for key in ("FAL_KEY", "REPLICATE_API_TOKEN", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(key, "test-key")


@pytest.fixture
def reference(tmp_path):
    path = tmp_path / "ref.png"
    Image.new("RGB", (40, 40), "blue").save(path)
    return path


async def test_fal_queue_flow_and_cost(tmp_path):
    seen, polls = [], 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal polls
        seen.append(req)
        url = str(req.url)
        if req.method == "POST":
            assert req.headers["authorization"] == "Key test-key"
            return httpx.Response(
                200,
                json={
                    "request_id": "r1",
                    "status_url": "https://queue.fal.run/owner/requests/r1/status",
                    "response_url": "https://queue.fal.run/owner/requests/r1",
                },
            )
        if url.endswith("/status"):
            polls += 1
            return httpx.Response(200, json={"status": "IN_PROGRESS" if polls < 3 else "COMPLETED"})
        if url.endswith("/requests/r1"):
            return httpx.Response(200, json={"images": [{"url": "https://cdn.test/a.jpg"}]})
        return httpx.Response(200, content=jpeg())

    p = FalImage(image_cfg("fal", "image_url"), RETRY, Ledger(1))
    p.transport, p.poll_s = httpx.MockTransport(handler), 0
    out = await p.generate_image("a flask", tmp_path / "o.png", reference=None, seed=7, scene=0)

    assert Image.open(out).format == "PNG"
    assert str(seen[0].url) == "https://queue.fal.run/owner/text-model"
    assert json.loads(seen[0].content) == {"prompt": "a flask", "output_format": "png", "seed": 7}
    assert polls == 3
    assert p.ledger.total_usd == 0.003


async def test_fal_reference_image_switches_model_and_price(tmp_path, reference):
    bodies = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            bodies.append((str(req.url), json.loads(req.content)))
            return httpx.Response(
                200, json={"status_url": "https://q/s/status", "response_url": "https://q/s"}
            )
        if str(req.url).endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        if str(req.url) == "https://q/s":
            return httpx.Response(200, json={"images": [{"url": "https://cdn.test/a.jpg"}]})
        return httpx.Response(200, content=jpeg())

    p = FalImage(image_cfg("fal", "image_url"), RETRY, Ledger(1))
    p.transport, p.poll_s = httpx.MockTransport(handler), 0
    await p.generate_image("x", tmp_path / "o.png", reference=reference, seed=None, scene=0)

    url, body = bodies[0]
    assert url.endswith("/owner/edit-model")
    assert body["image_url"].startswith("data:image/jpeg;base64,")
    assert "seed" not in body
    assert p.ledger.total_usd == 0.04


async def test_fal_failed_job_is_an_error(tmp_path):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(200, json={"status_url": "https://q/status", "response_url": "x"})
        return httpx.Response(
            200, json={"status": "COMPLETED", "error": "nsfw", "error_type": "content_policy"}
        )

    p = FalImage(image_cfg("fal", "image_url"), RETRY, Ledger(1))
    p.transport, p.poll_s = httpx.MockTransport(handler), 0
    with pytest.raises(ProviderError, match="content_policy"):
        await p.generate_image("x", tmp_path / "o.png", reference=None, seed=None, scene=0)
    assert p.ledger.rows == []


async def test_fal_retries_on_503(tmp_path):
    posts = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal posts
        if req.method == "POST":
            posts += 1
            if posts < 3:
                return httpx.Response(503, text="overloaded")
            return httpx.Response(
                200, json={"status_url": "https://q/s/status", "response_url": "https://q/s"}
            )
        if str(req.url).endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        if str(req.url) == "https://q/s":
            return httpx.Response(200, json={"images": [{"url": "https://cdn.test/a.jpg"}]})
        return httpx.Response(200, content=jpeg())

    p = FalImage(image_cfg("fal", "image_url"), RETRY, Ledger(1))
    p.transport, p.poll_s = httpx.MockTransport(handler), 0
    await p.generate_image("x", tmp_path / "o.png", reference=None, seed=None, scene=0)
    assert posts == 3 and p.ledger.rows[0].attempts == 3


async def test_fal_bad_key_is_not_retried(tmp_path):
    posts = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal posts
        posts += 1
        return httpx.Response(401, text="bad key")

    p = FalImage(image_cfg("fal", "image_url"), RETRY, Ledger(1))
    p.transport = httpx.MockTransport(handler)
    with pytest.raises(ProviderError, match="401"):
        await p.generate_image("x", tmp_path / "o.png", reference=None, seed=None, scene=0)
    assert posts == 1


@pytest.mark.parametrize("output", ["https://cdn.test/a.jpg", ["https://cdn.test/a.jpg"]])
async def test_replicate_polls_and_accepts_both_output_shapes(tmp_path, output):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "POST":
            assert req.headers["authorization"] == "Bearer test-key"
            assert req.headers["prefer"] == "wait"
            return httpx.Response(
                201, json={"status": "processing", "urls": {"get": "https://api.test/p/1"}}
            )
        if str(req.url) == "https://api.test/p/1":
            return httpx.Response(200, json={"status": "succeeded", "output": output})
        return httpx.Response(200, content=jpeg())

    p = ReplicateImage(image_cfg("replicate", "input_image"), RETRY, Ledger(1))
    p.transport, p.poll_s = httpx.MockTransport(handler), 0
    out = await p.generate_image("x", tmp_path / "o.png", reference=None, seed=3, scene=1)

    assert out.is_file()
    assert str(seen[0].url) == "https://api.replicate.com/v1/models/owner/text-model/predictions"
    assert json.loads(seen[0].content) == {
        "input": {"prompt": "x", "output_format": "png", "seed": 3}
    }


async def test_replicate_failed_prediction(tmp_path):
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"status": "failed", "error": "boom", "urls": {}})

    p = ReplicateImage(image_cfg("replicate", "input_image"), RETRY, Ledger(1))
    p.transport = httpx.MockTransport(handler)
    with pytest.raises(ProviderError, match="failed: boom"):
        await p.generate_image("x", tmp_path / "o.png", reference=None, seed=None, scene=0)


async def test_elevenlabs_writes_audio_and_bills_per_character(tmp_path):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=b"ID3fake-mp3")

    cfg = StageCfg(
        provider="elevenlabs",
        model="eleven_flash_v2_5",
        options={"voice_id": "voice123"},
        prices={"usd_per_1k_chars": 0.04},
    )
    p = ElevenLabsTTS(cfg, RETRY, Ledger(1))
    p.transport = httpx.MockTransport(handler)
    text = "x" * 500
    out = await p.synthesize(text, tmp_path / "a.mp3", scene=0)

    assert out.read_bytes() == b"ID3fake-mp3"
    req = seen[0]
    assert req.url.path == "/v1/text-to-speech/voice123"
    assert req.url.params["output_format"] == "mp3_44100_128"
    assert req.headers["xi-api-key"] == "test-key"
    assert json.loads(req.content) == {"text": text, "model_id": "eleven_flash_v2_5"}
    assert p.ledger.total_usd == pytest.approx(0.02)


async def test_missing_key_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.delenv("FAL_KEY")
    p = FalImage(image_cfg("fal", "image_url"), RETRY, Ledger(1))
    with pytest.raises(ProviderError, match="FAL_KEY is not set"):
        await p.generate_image("x", tmp_path / "o.png", reference=None, seed=None, scene=0)
