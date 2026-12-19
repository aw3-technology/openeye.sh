"""``openeye doctor`` — check the install and print a fix for each problem."""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import typer

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
_ICONS = {
    OK: "[green]✓[/green]",
    WARN: "[yellow]⚠[/yellow]",
    FAIL: "[red]✗[/red]",
    SKIP: "[dim]·[/dim]",
}

MIN_PYTHON = (3, 12)
DEFAULT_PORT = 8000
PACKAGE = "openeye-sh"

# extra -> modules that must import for it to work
EXTRAS: dict[str, list[str]] = {
    "yolo": ["ultralytics"],
    "depth": ["transformers", "torch"],
    "grounding": ["transformers", "torch"],
    "onnx": ["onnxruntime"],
    "sam": ["sam2", "torch"],
    "rfdetr": ["rfdetr"],
    "smolvla": ["lerobot", "torch"],
    "vlm": ["openai"],
    "camera": ["cv2"],
    "mcp": ["mcp"],
    "screen": ["mss"],
}
# registry adapter -> extra it needs
ADAPTER_EXTRA = {
    "yolov8": "yolo",
    "yolo26": "yolo",
    "depth_anything": "depth",
    "grounding_dino": "grounding",
    "sam2": "sam",
    "rfdetr": "rfdetr",
    "smolvla": "smolvla",
}


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""


# ── Helpers ──────────────────────────────────────────────────────────────


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _install_method() -> str:
    """How this copy of openeye-sh was installed: pipx, uv-tool or pip."""
    prefix = Path(sys.prefix).as_posix()
    if "/pipx/venvs/" in prefix or "/.local/pipx/" in prefix:
        return "pipx"
    if "/uv/tools/" in prefix:
        return "uv-tool"
    return "pip"


def install_cmd(extras: list[str]) -> str:
    spec = f'"{PACKAGE}[{",".join(extras)}]"' if extras else PACKAGE
    method = _install_method()
    if method == "pipx":
        # pipx can't add extras to an existing install; reinstall with them.
        return f"pipx install --force {spec}"
    if method == "uv-tool":
        return f"uv tool install --force {spec}"
    return f"{Path(sys.executable).name} -m pip install {spec}"


def upgrade_cmd() -> str:
    method = _install_method()
    if method == "pipx":
        return f"pipx upgrade {PACKAGE}  (or: pipx install --force {PACKAGE})"
    if method == "uv-tool":
        return f"uv tool upgrade {PACKAGE}"
    return f"{Path(sys.executable).name} -m pip install -U {PACKAGE}"


def _run(cmd: list[str], timeout: float = 20) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


# ── Checks ───────────────────────────────────────────────────────────────


def check_python() -> Check:
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) < MIN_PYTHON:
        return Check(
            "Python",
            FAIL,
            f"{ver} ({sys.executable}); openeye-sh needs >= 3.12",
            f"pipx install --python python3.12 --force {PACKAGE}",
        )
    return Check("Python", OK, f"{ver} ({sys.executable})")


def check_extras() -> list[Check]:
    installed = [e for e, mods in EXTRAS.items() if all(_has(m) for m in mods)]
    model_extras = [e for e in installed if e not in ("camera", "mcp", "screen")]
    detail = ", ".join(installed) if installed else "none"
    checks = []
    if model_extras:
        checks.append(Check("Extras", OK, f"installed: {detail}"))
    else:
        checks.append(
            Check(
                "Extras",
                WARN,
                f"no model backend installed (installed: {detail})",
                install_cmd(["yolo"]),
            )
        )

    # Downloaded models whose extra is missing can't run.
    try:
        from openeye_ai.registry import is_downloaded, load_registry

        registry = load_registry()
    except Exception:
        registry = {}
        is_downloaded = None  # type: ignore[assignment]
    missing: dict[str, list[str]] = {}
    for key, info in registry.items():
        adapter = str(info.get("adapter", "")).split(":")[0]
        extra = ADAPTER_EXTRA.get(adapter)
        if extra and is_downloaded and is_downloaded(key) and extra not in installed:
            missing.setdefault(extra, []).append(key)
    if missing:
        names = "; ".join(f"{', '.join(m)} need [{e}]" for e, m in missing.items())
        checks.append(
            Check(
                "Model deps",
                WARN,
                f"downloaded models can't run: {names}",
                install_cmd(sorted(set(installed) | set(missing))),
            )
        )
    return checks


def check_accelerator() -> Check:
    nvidia = shutil.which("nvidia-smi") is not None
    apple_silicon = sys.platform == "darwin" and platform.machine() == "arm64"
    if not _has("torch"):
        if nvidia or apple_silicon:
            hw = "NVIDIA GPU" if nvidia else "Apple Silicon"
            return Check(
                "GPU",
                SKIP,
                f"{hw} present; torch not installed, so torch models can't use it "
                "(YOLO/ONNX still run)",
            )
        return Check("GPU", SKIP, "CPU only (torch not installed)")
    try:
        import torch
    except Exception as e:  # broken torch install
        return Check(
            "GPU",
            FAIL,
            f"torch is installed but fails to import: {e}",
            f"{Path(sys.executable).name} -m pip install --force-reinstall torch",
        )
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        return Check(
            "GPU", OK, f"CUDA {torch.version.cuda} — {name} (torch {torch.__version__})"
        )
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        return Check("GPU", OK, f"Apple MPS (torch {torch.__version__})")
    if nvidia:
        return Check(
            "GPU",
            WARN,
            f"nvidia-smi found but torch {torch.__version__} has no CUDA "
            f"(torch.version.cuda={torch.version.cuda})",
            f"{Path(sys.executable).name} -m pip install --force-reinstall torch "
            "--index-url https://download.pytorch.org/whl/cu124",
        )
    if apple_silicon:
        return Check(
            "GPU",
            WARN,
            f"Apple Silicon but torch {torch.__version__} has no MPS",
            f"{Path(sys.executable).name} -m pip install -U torch",
        )
    return Check("GPU", SKIP, f"CPU only (torch {torch.__version__})")


def _mac_camera_auth() -> str | None:
    """AVFoundation camera authorization, if pyobjc is installed."""
    try:
        import AVFoundation  # type: ignore[import-not-found]
    except ImportError:
        return None
    status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
        AVFoundation.AVMediaTypeVideo
    )
    return {0: "not determined", 1: "restricted", 2: "denied", 3: "authorized"}.get(
        int(status), str(status)
    )


def check_opencv(probe_camera: bool) -> list[Check]:
    if not _has("cv2"):
        return [
            Check(
                "OpenCV",
                WARN,
                "not installed (needed for `openeye watch` and camera tools)",
                install_cmd(["camera"]),
            )
        ]
    try:
        import cv2

        checks = [Check("OpenCV", OK, f"{cv2.__version__}")]
    except Exception as e:
        return [
            Check(
                "OpenCV",
                FAIL,
                f"cv2 fails to import: {e}",
                f"{Path(sys.executable).name} -m pip install --force-reinstall "
                "opencv-python",
            )
        ]

    settings = (
        "System Settings > Privacy & Security > Camera: allow your terminal "
        "(or the app running openeye), then restart it"
    )
    if sys.platform == "darwin":
        auth = _mac_camera_auth()
        if auth == "authorized":
            checks.append(Check("Camera access", OK, "authorized for this app"))
        elif auth in ("denied", "restricted"):
            checks.append(
                Check("Camera access", FAIL, f"macOS camera access {auth}", settings)
            )
        elif auth == "not determined" and not probe_camera:
            checks.append(
                Check(
                    "Camera access",
                    SKIP,
                    "not asked yet; macOS prompts on first use",
                    "openeye doctor --camera",
                )
            )
    if probe_camera:
        cap = cv2.VideoCapture(0)
        try:
            ok = cap.isOpened() and cap.read()[0]
        finally:
            cap.release()
        if ok:
            checks.append(Check("Camera 0", OK, "opened and read a frame"))
        else:
            fix = (
                settings
                if sys.platform == "darwin"
                else "check the camera is connected and not in use"
            )
            checks.append(Check("Camera 0", FAIL, "could not read a frame", fix))
    elif sys.platform == "darwin" and not any(
        c.name == "Camera access" for c in checks
    ):
        checks.append(
            Check(
                "Camera access",
                SKIP,
                "not checked (opening the camera turns its light on)",
                "openeye doctor --camera",
            )
        )
    return checks


def check_models(verify: bool) -> list[Check]:
    from openeye_ai.config import MODELS_DIR

    checks: list[Check] = []
    if not MODELS_DIR.exists():
        return [
            Check("Model cache", WARN, f"{MODELS_DIR} does not exist", "openeye list")
        ]
    if not os.access(MODELS_DIR, os.W_OK):
        checks.append(
            Check(
                "Model cache",
                FAIL,
                f"{MODELS_DIR} is not writable",
                f"sudo chown -R $(whoami) {MODELS_DIR}",
            )
        )
    else:
        free_gb = shutil.disk_usage(MODELS_DIR).free / 1024**3
        status = OK if free_gb >= 2 else WARN
        checks.append(
            Check(
                "Model cache",
                status,
                f"{MODELS_DIR} ({free_gb:.1f} GB free)",
                "" if status == OK else "free up disk space before pulling models",
            )
        )

    try:
        from openeye_ai.registry import load_registry

        registry = load_registry()
    except Exception as e:
        checks.append(
            Check(
                "Models",
                FAIL,
                f"cannot load model registry: {e}",
                "openeye update-registry",
            )
        )
        return checks

    pulled, partial = [], []
    for d in sorted(p for p in MODELS_DIR.iterdir() if p.is_dir()):
        if (d / ".pulled").exists():
            pulled.append(d.name)
        elif d.name in registry and any(d.iterdir()):
            partial.append(d.name)
    if not pulled:
        checks.append(Check("Models", SKIP, "none downloaded", "openeye pull yolov8"))
    else:
        checks.append(Check("Models", OK, f"downloaded: {', '.join(pulled)}"))
    for name in partial:
        checks.append(
            Check(
                f"Model {name}",
                WARN,
                "incomplete download (no .pulled marker)",
                f"openeye pull {name}",
            )
        )

    if not verify:
        return checks
    from openeye_ai.utils.checksum import compute_checksum

    for name in pulled:
        info = registry.get(name)
        if not info:
            continue
        filename, checksum = info.get("filename"), info.get("checksum") or {}
        if not filename or not checksum.get("value"):
            continue
        path = MODELS_DIR / name / filename
        if not path.exists():
            checks.append(
                Check(
                    f"Model {name}",
                    WARN,
                    f"marked downloaded but {filename} is missing",
                    f"openeye pull {name} --force",
                )
            )
            continue
        try:
            actual = compute_checksum(path, checksum.get("algorithm", "sha256"))
        except (OSError, ValueError) as e:
            checks.append(Check(f"Model {name}", WARN, f"cannot hash {filename}: {e}"))
            continue
        if actual != checksum["value"]:
            checks.append(
                Check(
                    f"Model {name}",
                    FAIL,
                    f"{filename} checksum mismatch (corrupt or changed upstream)",
                    f"openeye pull {name} --force",
                )
            )
        else:
            checks.append(Check(f"Model {name}", OK, f"{filename} checksum OK"))
    return checks


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def check_port(port: int = DEFAULT_PORT) -> Check:
    if _port_free(port):
        return Check(f"Port {port}", OK, "free for `openeye serve`")
    # Something is listening; is it an OpenEye server? (localhost only)
    import httpx

    try:
        resp = httpx.get(f"http://127.0.0.1:{port}/health", timeout=2)
        body = resp.json() if resp.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        body = {}
    if isinstance(body, dict) and (
        "model" in body or body.get("status") in ("ok", "healthy")
    ):
        model = body.get("model", "?")
        return Check(
            f"Port {port}", OK, f"an OpenEye server is running (model {model})"
        )
    return Check(
        f"Port {port}",
        WARN,
        "in use by another program",
        f"lsof -nP -iTCP:{port} -sTCP:LISTEN  (or: openeye serve <model> --port {port + 1})",
    )


def check_api_key(online: bool) -> Check:
    key = os.environ.get("OPENEYE_API_KEY", "")
    get_key = "export OPENEYE_API_KEY=oe_...  (key from https://openeye.sh/dashboard/settings/api-keys)"
    if not key:
        return Check(
            "OPENEYE_API_KEY",
            SKIP,
            "not set (only needed for hosted `openeye api` / openeye_api_* tools)",
            get_key,
        )
    if not key.startswith("oe_"):
        return Check(
            "OPENEYE_API_KEY", WARN, "set, but doesn't start with oe_", get_key
        )
    masked = f"{key[:5]}…{key[-4:]}" if len(key) > 12 else "oe_…"
    if not online:
        return Check(
            "OPENEYE_API_KEY", OK, f"set ({masked}); run with --online to verify"
        )
    import httpx

    from openeye_ai import __version__

    base = os.environ.get("OPENEYE_API_URL", "https://openeye.sh").rstrip("/")
    try:
        resp = httpx.get(
            f"{base}/v1/usage",
            params={"days": 1},
            headers={
                "Authorization": f"Bearer {key}",
                "User-Agent": f"openeye-doctor/{__version__}",
            },
            timeout=10,
        )
    except httpx.HTTPError as e:
        return Check(
            "OPENEYE_API_KEY",
            WARN,
            f"could not reach {base}: {e}",
            "check your network and retry",
        )
    if resp.status_code in (401, 403):
        return Check(
            "OPENEYE_API_KEY",
            FAIL,
            f"rejected by {base} (HTTP {resp.status_code})",
            get_key,
        )
    if resp.status_code >= 400:
        return Check(
            "OPENEYE_API_KEY",
            WARN,
            f"{base} answered HTTP {resp.status_code}",
            "retry later",
        )
    balance = ""
    try:
        data = resp.json()
        for k in ("balance", "credits_remaining"):
            if data.get(k) is not None:
                balance = f", {data[k]} credits"
                break
    except ValueError:
        pass
    return Check("OPENEYE_API_KEY", OK, f"valid ({masked}{balance})")


def _claude_desktop_config() -> Path:
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library/Application Support/Claude/claude_desktop_config.json"
        )
    if sys.platform == "win32":
        return (
            Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
            / "Claude/claude_desktop_config.json"
        )
    return Path.home() / ".config/Claude/claude_desktop_config.json"


def _find_openeye_server(servers: dict) -> tuple[str, dict] | None:
    for name, cfg in (servers or {}).items():
        if not isinstance(cfg, dict):
            continue
        blob = json.dumps(cfg)
        if (
            "openeye" in name.lower()
            or "openeye-mcp" in blob
            or "openeye.sh/mcp" in blob
        ):
            return name, cfg
    return None


def _command_exists(cfg: dict) -> bool:
    cmd = cfg.get("command")
    if not cmd or cfg.get("url") or cfg.get("type") in ("http", "sse"):
        return True  # remote server or nothing to check
    return bool(shutil.which(cmd) or Path(cmd).expanduser().exists())


def check_mcp() -> list[Check]:
    checks: list[Check] = []
    add_cmd = "claude mcp add openeye -- openeye-mcp"

    if not _has("mcp"):
        checks.append(
            Check(
                "MCP package",
                WARN,
                "mcp not installed; openeye-mcp won't start",
                install_cmd(["mcp"]),
            )
        )
    elif not shutil.which("openeye-mcp"):
        checks.append(
            Check(
                "MCP package",
                WARN,
                "mcp installed but openeye-mcp is not on PATH",
                install_cmd(["mcp"]),
            )
        )
    else:
        checks.append(
            Check("MCP package", OK, f"openeye-mcp at {shutil.which('openeye-mcp')}")
        )

    # Claude Code: ~/.claude.json (user and per-project servers), else the CLI.
    found = None
    cc_config = Path.home() / ".claude.json"
    try:
        data = json.loads(cc_config.read_text(encoding="utf-8"))
        found = _find_openeye_server(data.get("mcpServers", {}))
        if not found:
            for proj in (data.get("projects") or {}).values():
                found = _find_openeye_server((proj or {}).get("mcpServers", {}))
                if found:
                    break
    except (OSError, ValueError, AttributeError):
        pass
    claude = shutil.which("claude")
    if found:
        name, cfg = found
        if _command_exists(cfg):
            checks.append(Check("Claude Code", OK, f"MCP server '{name}' configured"))
        else:
            checks.append(
                Check(
                    "Claude Code",
                    FAIL,
                    f"MCP server '{name}' runs {cfg.get('command')!r}, which doesn't exist",
                    f"claude mcp remove {name} && {add_cmd}",
                )
            )
    elif claude:
        out = _run([claude, "mcp", "list"], timeout=60)
        if (
            out
            and out.returncode == 0
            and re.search(r"(?im)^\s*\S*openeye\S*\s*:", out.stdout)
        ):
            checks.append(
                Check("Claude Code", OK, "openeye listed by `claude mcp list`")
            )
        else:
            checks.append(
                Check("Claude Code", WARN, "openeye MCP server not configured", add_cmd)
            )
    else:
        checks.append(Check("Claude Code", SKIP, "claude CLI not found"))

    desktop = _claude_desktop_config()
    if not desktop.exists():
        checks.append(Check("Claude Desktop", SKIP, "no claude_desktop_config.json"))
    else:
        try:
            servers = json.loads(desktop.read_text(encoding="utf-8")).get(
                "mcpServers", {}
            )
        except (OSError, ValueError, AttributeError) as e:
            checks.append(
                Check(
                    "Claude Desktop",
                    FAIL,
                    f"{desktop} is not valid JSON: {e}",
                    f"fix the JSON in {desktop}",
                )
            )
            return checks
        found = _find_openeye_server(servers)
        mcp_bin = shutil.which("openeye-mcp") or "openeye-mcp"
        snippet = (
            f'add to "mcpServers" in {desktop}: "openeye": {{"command": "{mcp_bin}"}}'
        )
        if not found:
            checks.append(
                Check("Claude Desktop", SKIP, "openeye not configured", snippet)
            )
        elif not _command_exists(found[1]):
            checks.append(
                Check(
                    "Claude Desktop",
                    FAIL,
                    f"'{found[0]}' runs {found[1].get('command')!r}, which doesn't exist "
                    "(Claude Desktop doesn't use your shell PATH; use an absolute path)",
                    snippet,
                )
            )
        else:
            checks.append(
                Check("Claude Desktop", OK, f"MCP server '{found[0]}' configured")
            )
    return checks


def _binary_version(path: str) -> str | None:
    out = _run([path, "--version"], timeout=30)
    if not out:
        return None
    m = re.search(r"v?(\d+\.\d+\.\d+\S*)", out.stdout + out.stderr)
    return m.group(1) if m else None


def _all_on_path(name: str) -> list[str]:
    seen, found = set(), []
    for d in os.environ.get("PATH", "").split(os.pathsep):
        cand = shutil.which(name, path=d) if d else None
        if cand:
            real = os.path.realpath(cand)
            if real not in seen:
                seen.add(real)
                found.append(cand)
    return found


def check_binary(online: bool) -> list[Check]:
    from openeye_ai import __version__

    checks: list[Check] = []
    found = _all_on_path("openeye")
    if not found:
        return [
            Check(
                "openeye on PATH",
                WARN,
                f"not found (this package is {__version__})",
                install_cmd([]),
            )
        ]
    first = found[0]
    ver = _binary_version(first)
    if ver is None:
        checks.append(
            Check(
                "openeye on PATH",
                WARN,
                f"{first} did not report a version",
                upgrade_cmd(),
            )
        )
    elif ver != __version__:
        checks.append(
            Check(
                "openeye on PATH",
                WARN,
                f"{first} is {ver} but this package is {__version__} (stale pipx/uv install?)",
                upgrade_cmd()
                if _install_method() != "pip"
                else f"pipx upgrade {PACKAGE}  (or remove the stale copy at {first})",
            )
        )
    else:
        checks.append(Check("openeye on PATH", OK, f"{first} ({ver})"))
    if len(found) > 1:
        others = []
        for path in found[1:4]:
            v = _binary_version(path)
            others.append(f"{path} ({v or '?'})")
        stale = any(f"({__version__})" not in o for o in others)
        checks.append(
            Check(
                "Duplicate installs",
                WARN if stale else SKIP,
                f"{len(found)} openeye binaries on PATH; {first} wins. Others: "
                + ", ".join(others),
                "remove the copies you don't use (pipx uninstall openeye-sh, "
                "uv tool uninstall openeye-sh or pip uninstall openeye-sh)"
                if stale
                else "",
            )
        )
    if online:
        import httpx

        try:
            latest = httpx.get(
                f"https://pypi.org/pypi/{PACKAGE}/json", timeout=10
            ).json()["info"]["version"]
        except (httpx.HTTPError, ValueError, KeyError):
            latest = None
        if latest and latest != __version__:
            checks.append(
                Check(
                    "Latest release",
                    WARN,
                    f"{latest} is on PyPI; you have {__version__}",
                    upgrade_cmd(),
                )
            )
        elif latest:
            checks.append(Check("Latest release", OK, f"{__version__} is the latest"))
    return checks


# ── Command ──────────────────────────────────────────────────────────────


def run_checks(
    *,
    online: bool = False,
    verify: bool = True,
    camera: bool = False,
    port: int = DEFAULT_PORT,
) -> list[Check]:
    steps: list[Callable[[], Check | list[Check]]] = [
        check_python,
        lambda: check_binary(online),
        check_extras,
        check_accelerator,
        lambda: check_opencv(camera),
        lambda: check_models(verify),
        lambda: check_port(port),
        lambda: check_api_key(online),
        check_mcp,
    ]
    results: list[Check] = []
    for step in steps:
        try:
            out = step()
        except Exception as e:  # a broken check must not hide the others
            name = getattr(step, "__name__", "check").replace("check_", "")
            out = Check(name, WARN, f"check crashed: {type(e).__name__}: {e}")
        results.extend(out if isinstance(out, list) else [out])
    return results


def doctor(
    json_output: bool = typer.Option(False, "--json", help="Print results as JSON."),
    online: bool = typer.Option(
        False,
        "--online",
        help="Also verify OPENEYE_API_KEY and check PyPI for updates.",
    ),
    quick: bool = typer.Option(
        False, "--quick", help="Skip model checksum verification."
    ),
    camera: bool = typer.Option(
        False, "--camera", help="Open camera 0 to test access (turns its light on)."
    ),
    port: int = typer.Option(
        DEFAULT_PORT, "--port", help="Port to check for `openeye serve`."
    ),
) -> None:
    """Check Python, extras, GPU, camera, models, port, API key and MCP setup."""
    from openeye_ai import __version__

    checks = run_checks(online=online, verify=not quick, camera=camera, port=port)
    failed = any(c.status == FAIL for c in checks)

    if json_output:
        payload = {
            "version": __version__,
            "ok": not failed,
            "summary": {
                s: sum(c.status == s for c in checks) for s in (OK, WARN, FAIL, SKIP)
            },
            "checks": [asdict(c) for c in checks],
        }
        typer.echo(json.dumps(payload, indent=2))
    else:
        from rich.console import Console
        from rich.table import Table

        table = Table(
            title=f"openeye doctor (openeye-sh {__version__})", show_lines=False
        )
        table.add_column("", width=1)
        table.add_column("Check", style="bold")
        table.add_column("Result", overflow="fold")
        table.add_column("Fix", style="cyan", overflow="fold")
        for c in checks:
            table.add_row(_ICONS[c.status], c.name, c.detail, c.fix)
        console = Console()
        console.print(table)
        n_warn = sum(c.status == WARN for c in checks)
        n_fail = sum(c.status == FAIL for c in checks)
        if n_fail:
            console.print(f"[red]{n_fail} problem(s)[/red], {n_warn} warning(s).")
        elif n_warn:
            console.print(f"[green]No failures[/green], {n_warn} warning(s).")
        else:
            console.print("[green]All good.[/green]")

    if failed:
        raise typer.Exit(code=1)
