"""gRPC endpoint (feature 25), in-process server, no network beyond loopback."""

from __future__ import annotations

import json
import re

import pytest

grpc = pytest.importorskip("grpc")

from openeye_ai.server.grpc_server import (  # noqa: E402
    MESSAGES,
    METHODS,
    PROTO_PATH,
    InferenceClient,
    start_grpc_server,
)
from serving_helpers import jpeg, make_app  # noqa: E402


async def _serve(**kw):
    app, loader, primary = make_app(**kw)
    server, port = await start_grpc_server(app.state.server, "127.0.0.1:0")
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    return app, server, channel


@pytest.mark.asyncio
async def test_predict_health_and_model_routing():
    app, server, channel = await _serve()
    try:
        client = InferenceClient(channel)
        resp = await client.predict(jpeg((10, 6)), request_id="r1")
        assert resp.model == "yolov8"
        assert resp.task == "detection"
        assert (resp.width, resp.height) == (10, 6)
        assert resp.request_id == "r1"
        assert resp.objects[0].label == "yolov8"
        assert abs(resp.objects[0].bbox.w - 0.2) < 1e-6
        full = json.loads(resp.result_json)
        assert full["image"]["source"] == "grpc"

        resp = await client.predict(jpeg(), model="sam2")
        assert resp.model == "sam2" and resp.task == "segmentation"

        health = await client.health()
        assert health.status == "ok"
        assert list(health.models) == ["yolov8", "sam2", "depth-anything"]
        assert set(health.loaded_models) == {"yolov8", "sam2"}
    finally:
        await channel.close()
        await server.stop(None)


@pytest.mark.asyncio
async def test_predict_errors():
    app, server, channel = await _serve()
    try:
        client = InferenceClient(channel)
        with pytest.raises(grpc.aio.AioRpcError) as e:
            await client.predict(jpeg(), model="nope")
        assert e.value.code() == grpc.StatusCode.NOT_FOUND
        with pytest.raises(grpc.aio.AioRpcError) as e:
            await client.predict(b"not an image")
        assert e.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    finally:
        await channel.close()
        await server.stop(None)


@pytest.mark.asyncio
async def test_stream_predict():
    app, server, channel = await _serve()
    try:
        client = InferenceClient(channel)
        Req = client.M["PredictRequest"]

        async def frames():
            yield Req(image=jpeg(), request_id="a")
            yield Req(image=b"bad", request_id="b")
            yield Req(image=jpeg(), model="depth-anything", request_id="c")

        out = [r async for r in client.stream_predict(frames())]
        assert [r.request_id for r in out] == ["a", "b", "c"]
        assert out[0].model == "yolov8" and not out[0].error
        assert out[1].error == "Cannot decode image"
        assert out[2].model == "depth-anything"
    finally:
        await channel.close()
        await server.stop(None)


@pytest.mark.asyncio
async def test_grpc_auth():
    app, server, channel = await _serve(api_key="k")
    try:
        with pytest.raises(grpc.aio.AioRpcError) as e:
            await InferenceClient(channel).health()
        assert e.value.code() == grpc.StatusCode.UNAUTHENTICATED
        with pytest.raises(grpc.aio.AioRpcError) as e:
            await InferenceClient(channel, api_key="wrong").predict(jpeg())
        assert e.value.code() == grpc.StatusCode.UNAUTHENTICATED
        assert (await InferenceClient(channel, api_key="k").health()).status == "ok"
    finally:
        await channel.close()
        await server.stop(None)


def test_grpc_started_by_app_lifecycle():
    from starlette.testclient import TestClient

    app, _, _ = make_app(grpc_port=0, grpc_host="127.0.0.1")
    with TestClient(app):
        assert app.state.server.grpc_server is not None
    assert app.state.server.grpc_server is None


def test_proto_file_matches_runtime_descriptor():
    """The committed .proto (for client codegen) and the runtime descriptor agree."""
    text = PROTO_PATH.read_text()
    assert "package openeye.v1;" in text
    for name, fields in MESSAGES:
        block = re.search(rf"message {name} \{{([^}}]*)\}}", text)
        assert block, name
        found = re.findall(
            r"^\s*(repeated\s+)?(\w+)\s+(\w+)\s*=\s*(\d+);", block.group(1), re.M
        )
        got = sorted((f[2], int(f[3]), f[1], bool(f[0])) for f in found)
        want = sorted(
            (fname, num, mtype or ftype, rep)
            for fname, num, ftype, rep, mtype in fields
        )
        assert got == want, name
    for name, req, resp, cs, ss in METHODS:
        sig = rf"rpc {name}\({'stream ' if cs else ''}{req}\) returns \({'stream ' if ss else ''}{resp}\);"
        assert re.search(sig, text), name
