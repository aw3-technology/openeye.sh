"""MCP image input (path/url/base64, SSRF checks) and annotated image output."""

from __future__ import annotations

import base64
import io
import json

import httpx
import pytest

pytest.importorskip("mcp")

from mcp.types import ImageContent, TextContent
from openeye_ai.mcp import images, server
from PIL import Image


def _png_bytes(size=(64, 48), color=(10, 20, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


PNG = _png_bytes()
PNG_B64 = base64.b64encode(PNG).decode()
DETECTION = {
    "model": "yolov8",
    "task": "detection",
    "image": {"width": 64, "height": 48, "source": "x"},
    "objects": [
        {
            "label": "cup",
            "confidence": 0.9,
            "bbox": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5},
        }
    ],
    "inference_ms": 3.0,
}


# ── Source selection ────────────────────────────────────────────────────


def test_exactly_one_source_required():
    with pytest.raises(images.ImageInputError, match="Give one of"):
        images.check_one_source(image_path=None, image_url="", image_base64=None)
    with pytest.raises(images.ImageInputError, match="only one"):
        images.check_one_source(
            image_path="a.jpg", image_url="http://x", image_base64=None
        )
    assert images.check_one_source(
        image_path=None, image_url="u", image_base64=None
    ) == (
        "image_url",
        "u",
    )


# ── base64 ──────────────────────────────────────────────────────────────


def test_decode_plain_and_data_url():
    assert images.decode_base64_image(PNG_B64) == PNG
    assert images.decode_base64_image(f"data:image/png;base64,{PNG_B64}") == PNG


def test_decode_rejects_garbage_and_oversize():
    with pytest.raises(images.ImageInputError, match="not valid base64"):
        images.decode_base64_image("!!!not base64!!!")
    with pytest.raises(images.ImageInputError, match="larger than"):
        images.decode_base64_image(PNG_B64, max_bytes=10)
    with pytest.raises(images.ImageInputError, match="base64 data URLs"):
        images.decode_base64_image("data:image/png,rawbytes")


@pytest.mark.asyncio
async def test_resolved_image_base64_temp_file_is_cleaned_up():
    async with images.resolved_image(image_base64=PNG_B64) as path:
        assert path.suffix == ".png"
        assert path.read_bytes() == PNG
    assert not path.exists()


@pytest.mark.asyncio
async def test_resolved_image_rejects_non_image():
    payload = base64.b64encode(b"hello, not an image").decode()
    with pytest.raises(images.ImageInputError, match="Not a readable image"):
        async with images.resolved_image(image_base64=payload):
            pass


@pytest.mark.asyncio
async def test_resolved_image_missing_path(tmp_path):
    with pytest.raises(images.ImageInputError, match="image not found"):
        async with images.resolved_image(image_path=str(tmp_path / "nope.png")):
            pass


# ── URL fetch (SSRF-safe) ───────────────────────────────────────────────


@pytest.fixture()
def fake_dns(monkeypatch):
    """Map hostnames to IPs without touching the network."""
    table = {"public.example": "93.184.216.34", "internal.example": "10.0.0.5"}

    async def resolve(host, port):
        return [table.get(host, host)]

    monkeypatch.setattr(images, "_resolve", resolve)
    monkeypatch.delenv(images.ALLOW_PRIVATE_ENV, raising=False)
    return table


@pytest.fixture()
def mock_http(monkeypatch):
    """Route httpx.AsyncClient through a MockTransport; handler is settable."""
    state = {"handler": lambda req: httpx.Response(200, content=PNG), "requests": []}
    real = httpx.AsyncClient

    def handler(request):
        state["requests"].append(str(request.url))
        return state["handler"](request)

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return state


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://public.example/a.png",
        "http://127.0.0.1/a.png",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/a.png",
        "http://internal.example/a.png",
        "http://user:pw@public.example/a.png",
    ],
)
async def test_fetch_refuses_unsafe_urls(fake_dns, mock_http, url):
    with pytest.raises(images.ImageInputError):
        await images.fetch_image_url(url)
    assert mock_http["requests"] == []


@pytest.mark.asyncio
async def test_fetch_public_url(fake_dns, mock_http):
    data = await images.fetch_image_url("https://public.example/cat.png")
    assert data == PNG


@pytest.mark.asyncio
async def test_fetch_rechecks_redirect_targets(fake_dns, mock_http):
    def handler(req):
        if req.url.host == "public.example":
            return httpx.Response(
                302, headers={"location": "http://internal.example/x"}
            )
        return httpx.Response(200, content=PNG)

    mock_http["handler"] = handler
    with pytest.raises(images.ImageInputError, match="private or local"):
        await images.fetch_image_url("https://public.example/cat.png")
    assert mock_http["requests"] == ["https://public.example/cat.png"]


@pytest.mark.asyncio
async def test_fetch_size_cap(fake_dns, mock_http):
    mock_http["handler"] = lambda req: httpx.Response(200, content=b"x" * 5000)
    with pytest.raises(images.ImageInputError, match="larger than"):
        await images.fetch_image_url("https://public.example/big", max_bytes=1000)


@pytest.mark.asyncio
async def test_fetch_http_error(fake_dns, mock_http):
    mock_http["handler"] = lambda req: httpx.Response(404)
    with pytest.raises(images.ImageInputError, match="HTTP 404"):
        await images.fetch_image_url("https://public.example/missing.png")


@pytest.mark.asyncio
async def test_fetch_timeout(fake_dns, mock_http):
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    mock_http["handler"] = handler
    with pytest.raises(images.ImageInputError, match="timed out"):
        await images.fetch_image_url("https://public.example/slow.png")


@pytest.mark.asyncio
async def test_private_urls_allowed_with_env(fake_dns, mock_http, monkeypatch):
    monkeypatch.setenv(images.ALLOW_PRIVATE_ENV, "1")
    assert await images.fetch_image_url("http://127.0.0.1:9000/a.png") == PNG


# ── Annotation ──────────────────────────────────────────────────────────


def _decode_png(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    assert img.format == "PNG"
    return img.convert("RGB")


def test_annotate_draws_boxes(tmp_path):
    src = tmp_path / "in.png"
    src.write_bytes(PNG)
    out = images.annotate_png(src, json.loads(json.dumps(DETECTION)))
    img = _decode_png(out)
    assert img.size == (64, 48)
    assert img.tobytes() != Image.open(src).convert("RGB").tobytes()


def test_annotate_masks_and_nothing_to_draw(tmp_path):
    src = tmp_path / "in.png"
    src.write_bytes(PNG)
    mask = Image.new("L", (64, 48), 0)
    mask.paste(255, (0, 0, 32, 24))
    buf = io.BytesIO()
    mask.save(buf, format="PNG")
    result = {
        "segmentation_masks": [
            {
                "mask": base64.b64encode(buf.getvalue()).decode(),
                "area": 768,
                "bbox": {"x": 0, "y": 0, "w": 0.5, "h": 0.5},
            }
        ]
    }
    img = _decode_png(images.annotate_png(src, result))
    assert img.getpixel((5, 5)) != (10, 20, 30)  # tinted
    assert img.getpixel((60, 40)) == (10, 20, 30)  # untouched
    assert images.annotate_png(src, {"objects": []}) is None


def test_annotate_returns_depth_map(tmp_path):
    src = tmp_path / "in.png"
    src.write_bytes(PNG)
    depth = base64.b64encode(_png_bytes((32, 32), (200, 200, 200))).decode()
    img = _decode_png(images.annotate_png(src, {"depth_map": depth}))
    assert img.size == (32, 32)


def test_large_images_are_downscaled():
    big = Image.new("RGB", (4000, 1000))
    img = _decode_png(images.to_png(big, max_side=1000))
    assert img.size == (1000, 250)


# ── Tools ───────────────────────────────────────────────────────────────


@pytest.fixture()
def fake_cli(monkeypatch):
    calls = []

    async def run_cli(*args, **kwargs):
        calls.append(args)
        # The temp file must exist while the CLI runs.
        assert __import__("pathlib").Path(args[2]).exists()
        return {"returncode": 0, "stdout": json.dumps(DETECTION), "stderr": "summary"}

    monkeypatch.setattr(server, "run_cli", run_cli)
    return calls


@pytest.mark.asyncio
async def test_run_base64_with_annotation(fake_cli):
    out = await server.openeye_run("yolov8", image_base64=PNG_B64, annotate=True)
    assert isinstance(out, list)
    assert isinstance(out[0], TextContent) and json.loads(out[0].text)["objects"]
    assert isinstance(out[1], ImageContent) and out[1].mimeType == "image/png"
    _decode_png(base64.b64decode(out[1].data))
    tmp = fake_cli[0][2]
    assert not __import__("pathlib").Path(tmp).exists()


@pytest.mark.asyncio
async def test_run_passes_prompt_and_confidence(fake_cli, tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(PNG)
    out = await server.openeye_run(
        "grounding-dino", image=str(p), prompt="cat", confidence=0.4
    )
    assert fake_cli[0] == ("run", "grounding-dino", str(p), "-p", "cat", "-c", "0.4")
    assert isinstance(out, str)


@pytest.mark.asyncio
async def test_run_pretty_annotates_from_stdout_json(fake_cli, tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(PNG)
    out = await server.openeye_run(
        "yolov8", image_path=str(p), pretty=True, annotate=True
    )
    assert out[0].text == "summary"
    assert isinstance(out[1], ImageContent)


@pytest.mark.asyncio
async def test_run_source_validation(fake_cli, tmp_path):
    assert "Give one of" in await server.openeye_run("yolov8")
    out = await server.openeye_run(
        "yolov8", image_path="a.png", image_url="https://x/y.png"
    )
    assert "only one" in out
    assert "not both" in await server.openeye_run("yolov8", image="a", image_path="b")
    assert fake_cli == []


@pytest.mark.asyncio
async def test_api_detect_url_and_annotate(monkeypatch):
    async def fetch(url, **kw):
        assert kw["max_bytes"] == server.HOSTED_MAX_BYTES
        return PNG

    sent = {}

    async def api_call(method, path, *, image=None, data=None, **kw):
        sent.update(path=path, image=image, data=data)
        assert __import__("pathlib").Path(image).read_bytes() == PNG
        return json.dumps(DETECTION)

    monkeypatch.setattr(images, "fetch_image_url", fetch)
    monkeypatch.setattr(server, "_api_call", api_call)
    out = await server.openeye_api_detect(
        image_url="https://example.com/a.png", annotate=True
    )
    assert sent["path"] == "/v1/detect"
    assert isinstance(out[1], ImageContent)


@pytest.mark.asyncio
async def test_api_describe_base64(monkeypatch):
    async def api_call(method, path, *, image=None, data=None, **kw):
        return f"{path} {data['prompt']}"

    monkeypatch.setattr(server, "_api_call", api_call)
    out = await server.openeye_api_describe(image_base64=PNG_B64, prompt="what?")
    assert out == "/v1/describe what?"
    assert "Give one of" in await server.openeye_api_describe()
