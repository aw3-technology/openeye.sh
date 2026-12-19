"""One place to pick the compute device for every adapter.

Order is cuda > mps > cpu. ``--device`` on ``openeye run`` (or the
``OPENEYE_DEVICE`` env var, which ``--device`` sets) overrides it. ONNX models
pick execution providers from the same setting, plus ``OPENEYE_BACKEND``
(``--backend coreml`` sets it) to ask for CoreML on Apple Silicon.
"""

from __future__ import annotations

import os
import platform

DEVICE_ENV = "OPENEYE_DEVICE"
BACKEND_ENV = "OPENEYE_BACKEND"
_VALID_PREFIXES = ("auto", "cpu", "cuda", "mps")


class DeviceError(RuntimeError):
    """The requested device is invalid or not available on this machine."""


def normalize_device(value: str | None) -> str | None:
    """Validate a device string; return None for auto/empty."""
    if value is None:
        return None
    v = value.strip().lower()
    if not v or v == "auto":
        return None
    if v.isdigit():  # "0" -> "cuda:0", like torch/ultralytics accept
        v = f"cuda:{v}"
    if not v.startswith(_VALID_PREFIXES) or (
        v.startswith("cuda:") and not v[5:].isdigit()
    ):
        raise DeviceError(
            f"Unknown device '{value}'. Use one of: auto, cpu, cuda, cuda:N, mps."
        )
    return v


def requested_device() -> str | None:
    """The device asked for via OPENEYE_DEVICE (None means auto)."""
    return normalize_device(os.environ.get(DEVICE_ENV))


def set_requested_device(value: str | None) -> None:
    """Record a --device choice for this process (and adapters loaded in it)."""
    dev = normalize_device(value)
    if dev is None:
        os.environ.pop(DEVICE_ENV, None)
    else:
        os.environ[DEVICE_ENV] = dev


def is_apple_silicon() -> bool:
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def select_device(preferred: str | None = None, *, allow_mps: bool = True) -> str:
    """Return the torch device to use: explicit choice, else cuda > mps > cpu.

    ``allow_mps=False`` is for models known to misbehave on MPS: auto
    selection skips it, but an explicit ``--device mps`` is still honoured.
    """
    from openeye_ai.utils.hardware import detect_hardware

    choice = normalize_device(preferred) or requested_device()
    hw = detect_hardware()
    if choice:
        if choice.startswith("cuda") and not hw["cuda"]:
            raise DeviceError(
                f"Device '{choice}' requested but CUDA is not available "
                "(no NVIDIA GPU, or torch was installed without CUDA)."
            )
        if choice == "mps" and not hw["mps"]:
            raise DeviceError(
                "Device 'mps' requested but Apple Metal (MPS) is not available. "
                "It needs an Apple Silicon Mac and a torch build with MPS."
            )
        return choice
    if hw["cuda"]:
        return "cuda"
    if hw["mps"] and allow_mps:
        return "mps"
    return "cpu"


def ultralytics_device(*, allow_mps: bool = True) -> str:
    """select_device() spelled the way ultralytics' ``device=`` expects."""
    dev = select_device(allow_mps=allow_mps)
    if dev == "cuda":
        return "0"
    if dev.startswith("cuda:"):
        return dev.split(":", 1)[1]
    return dev


def onnx_providers(backend: str | None = None) -> list[str]:
    """Ordered ONNX Runtime execution providers for the current settings.

    - backend ``coreml`` (or device ``mps``): CoreMLExecutionProvider, then CPU.
    - backend ``tensorrt``: TensorRT, CUDA, CPU.
    - device ``cpu``: CPU only.
    - device ``cuda``/auto: CUDA when the installed onnxruntime has it, then
      DirectML (Windows, ``onnxruntime-directml``) in auto mode, then CPU.

    Auto never picks CoreML: its first-run compile is slow and not every
    graph converts, so it stays opt-in.
    """
    try:
        import onnxruntime as ort

        available = set(ort.get_available_providers())
    except ImportError:  # loading will report the missing extra
        return ["CPUExecutionProvider"]
    backend = (backend or os.environ.get(BACKEND_ENV) or "").strip().lower() or None
    device = requested_device()

    if backend == "coreml" or (backend is None and device == "mps"):
        if "CoreMLExecutionProvider" not in available:
            raise DeviceError(
                "CoreML was requested but this onnxruntime build has no "
                "CoreMLExecutionProvider (it ships in the macOS onnxruntime wheels). "
                f"Available: {', '.join(sorted(available))}"
            )
        return ["CoreMLExecutionProvider", "CPUExecutionProvider"]
    if backend == "tensorrt":
        wanted = ["TensorrtExecutionProvider", "CUDAExecutionProvider"]
    elif device == "cpu":
        wanted = []
    elif device and device.startswith("cuda"):
        if "CUDAExecutionProvider" not in available:
            raise DeviceError(
                "CUDA was requested but this onnxruntime build has no "
                'CUDAExecutionProvider. Install "openeye-sh[onnx-gpu]".'
            )
        wanted = ["CUDAExecutionProvider"]
    else:
        # DmlExecutionProvider only exists in the Windows onnxruntime-directml build.
        wanted = ["CUDAExecutionProvider", "DmlExecutionProvider"]
    return [p for p in wanted if p in available] + ["CPUExecutionProvider"]


def coreml_available() -> dict[str, bool]:
    """What CoreML paths this machine can use (without importing heavy deps)."""
    import importlib.util

    on_mac = platform.system() == "Darwin"
    ort_coreml = False
    if importlib.util.find_spec("onnxruntime") is not None:
        try:
            import onnxruntime as ort

            ort_coreml = "CoreMLExecutionProvider" in ort.get_available_providers()
        except Exception:
            ort_coreml = False
    return {
        "macos": on_mac,
        "onnxruntime_coreml": ort_coreml,
        "coremltools": on_mac and importlib.util.find_spec("coremltools") is not None,
    }
