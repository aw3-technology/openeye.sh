"""Optional gRPC endpoint: ``openeye serve yolov8 --grpc-port 50051``.

Needs ``pip install 'openeye-sh[grpc]'`` (grpcio + protobuf). The service is
described in ``proto/openeye.proto``; rather than committing protoc output
(which pins protobuf/grpcio runtime versions), the message classes are built
at runtime from an equivalent FileDescriptorProto, and the service is
registered with grpc's generic handlers. Clients can codegen from the
.proto, or use ``InferenceClient`` below.

The gRPC server runs on the same asyncio loop as FastAPI and goes through
the same inference path (model routing, batching, hot reload).
"""

from __future__ import annotations

import io
import json
import logging
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SERVICE = "openeye.v1.Inference"
PROTO_PATH = Path(__file__).resolve().parent / "proto" / "openeye.proto"

# (message, [(field, number, type, repeated, message_type)])
_T = {"string": 9, "bytes": 12, "float": 2, "double": 1, "int32": 5, "message": 11}
MESSAGES: list[tuple[str, list[tuple[str, int, str, bool, str | None]]]] = [
    (
        "PredictRequest",
        [
            ("image", 1, "bytes", False, None),
            ("model", 2, "string", False, None),
            ("prompt", 3, "string", False, None),
            ("request_id", 4, "string", False, None),
        ],
    ),
    (
        "BBox",
        [
            ("x", 1, "float", False, None),
            ("y", 2, "float", False, None),
            ("w", 3, "float", False, None),
            ("h", 4, "float", False, None),
        ],
    ),
    (
        "DetectedObject",
        [
            ("label", 1, "string", False, None),
            ("confidence", 2, "float", False, None),
            ("bbox", 3, "message", False, "BBox"),
        ],
    ),
    (
        "PredictResponse",
        [
            ("model", 1, "string", False, None),
            ("task", 2, "string", False, None),
            ("objects", 3, "message", True, "DetectedObject"),
            ("inference_ms", 4, "double", False, None),
            ("width", 5, "int32", False, None),
            ("height", 6, "int32", False, None),
            ("result_json", 7, "string", False, None),
            ("request_id", 8, "string", False, None),
            ("error", 9, "string", False, None),
        ],
    ),
    ("HealthRequest", []),
    (
        "HealthResponse",
        [
            ("status", 1, "string", False, None),
            ("model", 2, "string", False, None),
            ("models", 3, "string", True, None),
            ("loaded_models", 4, "string", True, None),
            ("uptime_seconds", 5, "double", False, None),
        ],
    ),
]
METHODS = [
    ("Predict", "PredictRequest", "PredictResponse", False, False),
    ("Health", "HealthRequest", "HealthResponse", False, False),
    ("StreamPredict", "PredictRequest", "PredictResponse", True, True),
]


@lru_cache(maxsize=1)
def messages() -> dict[str, Any]:
    """Build the protobuf message classes (cached)."""
    from google.protobuf import descriptor_pb2, descriptor_pool

    fdp = descriptor_pb2.FileDescriptorProto(
        name="openeye/v1/openeye.proto", package="openeye.v1", syntax="proto3"
    )
    for mname, fields in MESSAGES:
        msg = fdp.message_type.add(name=mname)
        for fname, num, ftype, repeated, mtype in fields:
            f = msg.field.add(name=fname, number=num, type=_T[ftype])
            f.label = 3 if repeated else 1  # LABEL_REPEATED / LABEL_OPTIONAL
            f.json_name = _json_name(fname)
            if mtype:
                f.type_name = f".openeye.v1.{mtype}"
    svc = fdp.service.add(name="Inference")
    for name, req, resp, cs, ss in METHODS:
        svc.method.add(
            name=name,
            input_type=f".openeye.v1.{req}",
            output_type=f".openeye.v1.{resp}",
            client_streaming=cs,
            server_streaming=ss,
        )
    pool = descriptor_pool.DescriptorPool()
    pool.Add(fdp)
    out = {}
    for mname, _ in MESSAGES:
        desc = pool.FindMessageTypeByName(f"openeye.v1.{mname}")
        out[mname] = _message_class(desc)
    return out


def _json_name(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(p.title() for p in rest)


def _message_class(desc):
    from google.protobuf import message_factory

    get = getattr(message_factory, "GetMessageClass", None)
    if get is not None:
        return get(desc)
    return message_factory.MessageFactory(desc.file.pool).GetPrototype(
        desc
    )  # pragma: no cover


# ── Server ──────────────────────────────────────────────────────────


def _authorized(state, context) -> bool:
    key = getattr(state, "api_key", None)
    if not key:
        return True
    from openeye_ai.server.auth import extract_token, key_matches

    md = {k.lower(): v for k, v in (context.invocation_metadata() or ())}
    return key_matches(extract_token(md), key)


def _to_response(M, data, name, info, w, h, request_id):
    from openeye_ai.server.inference import build_result

    result = build_result(data, name, info, w, h, "grpc").model_dump()
    resp = M["PredictResponse"](
        model=name,
        task=result["task"],
        inference_ms=float(result.get("inference_ms") or 0.0),
        width=w,
        height=h,
        result_json=json.dumps(result, default=str),
        request_id=request_id,
    )
    for obj in result.get("objects", []):
        b = obj["bbox"]
        resp.objects.add(
            label=obj["label"],
            confidence=obj["confidence"],
            bbox=M["BBox"](x=b["x"], y=b["y"], w=b["w"], h=b["h"]),
        )
    return resp


class _Servicer:
    def __init__(self, state):
        self.state = state
        self.M = messages()

    async def _predict_one(self, req):
        """Returns (response, grpc status code or None, message)."""
        import grpc
        from PIL import Image

        from openeye_ai.server.inference import (
            ModelLoadError,
            UnknownModelError,
            predict_image,
        )
        from openeye_ai.server.queue import QueueFullError

        try:
            img = Image.open(io.BytesIO(req.image)).convert("RGB")
        # Any decoder error (plugins such as ultralytics' HEIF hook can raise
        # ImportError for unknown bytes) is the client's bad input.
        except Exception:
            return None, grpc.StatusCode.INVALID_ARGUMENT, "Cannot decode image"
        try:
            data, name, info = await predict_image(
                self.state, img, model=req.model or None, prompt=req.prompt or None
            )
        except UnknownModelError as e:
            return None, grpc.StatusCode.NOT_FOUND, str(e)
        except QueueFullError:
            return None, grpc.StatusCode.RESOURCE_EXHAUSTED, "Server busy"
        except ModelLoadError as e:
            return None, grpc.StatusCode.UNAVAILABLE, str(e)
        except Exception as e:
            logger.error("gRPC inference failed: %s", e)
            return None, grpc.StatusCode.INTERNAL, "Inference failed"
        w, h = img.size
        return _to_response(self.M, data, name, info, w, h, req.request_id), None, ""

    async def Predict(self, req, context):
        import grpc

        if not _authorized(self.state, context):
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED, "Invalid or missing API key"
            )
        resp, code, msg = await self._predict_one(req)
        if code is not None:
            await context.abort(code, msg)
        return resp

    async def Health(self, req, context):
        import grpc

        if not _authorized(self.state, context):
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED, "Invalid or missing API key"
            )
        mm = self.state.models
        return self.M["HealthResponse"](
            status="ok",
            model=self.state.model_name,
            models=mm.names,
            loaded_models=mm.loaded_names(),
            uptime_seconds=round(time.time() - self.state.start_time, 1),
        )

    async def StreamPredict(self, request_iterator, context):
        import grpc

        if not _authorized(self.state, context):
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED, "Invalid or missing API key"
            )
        async for req in request_iterator:
            resp, code, msg = await self._predict_one(req)
            if code is not None:
                resp = self.M["PredictResponse"](request_id=req.request_id, error=msg)
            yield resp


def _handler(state):
    import grpc

    M = messages()
    s = _Servicer(state)
    handlers = {}
    for name, req, resp, cs, ss in METHODS:
        kw = dict(
            request_deserializer=M[req].FromString,
            response_serializer=M[resp].SerializeToString,
        )
        fn = getattr(s, name)
        if cs and ss:
            handlers[name] = grpc.stream_stream_rpc_method_handler(fn, **kw)
        else:
            handlers[name] = grpc.unary_unary_rpc_method_handler(fn, **kw)
    return grpc.method_handlers_generic_handler(SERVICE, handlers)


async def start_grpc_server(state, address: str = "0.0.0.0:50051"):
    """Start a grpc.aio server on the running loop. Returns (server, port)."""
    try:
        import grpc
    except ImportError as exc:
        raise RuntimeError("gRPC needs: pip install 'openeye-sh[grpc]'") from exc
    server = grpc.aio.server()
    server.add_generic_rpc_handlers((_handler(state),))
    port = server.add_insecure_port(address)
    if not port:
        raise RuntimeError(f"Could not bind gRPC server to {address}")
    await server.start()
    logger.info("gRPC server listening on %s (port %d)", address, port)
    return server, port


# ── Client helper ───────────────────────────────────────────────────


class InferenceClient:
    """Minimal async client without generated stubs::

    async with grpc.aio.insecure_channel("localhost:50051") as ch:
        client = InferenceClient(ch, api_key="...")
        resp = await client.predict(open("img.jpg", "rb").read(), model="yolov8")
    """

    def __init__(self, channel, api_key: str | None = None):
        M = messages()
        self.M = M
        self._md = (("authorization", f"Bearer {api_key}"),) if api_key else None
        path = f"/{SERVICE}/"
        self._predict = channel.unary_unary(
            path + "Predict",
            request_serializer=M["PredictRequest"].SerializeToString,
            response_deserializer=M["PredictResponse"].FromString,
        )
        self._health = channel.unary_unary(
            path + "Health",
            request_serializer=M["HealthRequest"].SerializeToString,
            response_deserializer=M["HealthResponse"].FromString,
        )
        self._stream = channel.stream_stream(
            path + "StreamPredict",
            request_serializer=M["PredictRequest"].SerializeToString,
            response_deserializer=M["PredictResponse"].FromString,
        )

    async def predict(
        self, image: bytes, model: str = "", prompt: str = "", request_id: str = ""
    ):
        req = self.M["PredictRequest"](
            image=image, model=model, prompt=prompt, request_id=request_id
        )
        return await self._predict(req, metadata=self._md)

    async def health(self):
        return await self._health(self.M["HealthRequest"](), metadata=self._md)

    def stream_predict(self, requests):
        """``requests``: async/sync iterable of PredictRequest; returns a call
        you can ``async for`` over."""
        return self._stream(requests, metadata=self._md)
