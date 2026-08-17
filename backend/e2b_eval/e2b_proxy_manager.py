"""Lifecycle for the tool-call-parsing proxy sandbox.

Runs tool_proxy.py inside a DEDICATED E2B sandbox (never the task sandbox),
exposes it via E2B's get_host() public URL, and keeps it alive for the eval.
The tinker API key lives only here.

Verified facts baked in:
- E2B default timeout is 5 min and on_timeout=KILL, so we set a long timeout.
- background=True processes die when the SDK connection closes; we launch with
  `setsid nohup ... </dev/null &` so the proxy survives independently.
"""

from __future__ import annotations

import asyncio
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from e2b import AsyncSandbox

from backend.e2b_eval.proxy_template import ensure_proxy_template

_PROXY_SCRIPT = Path(__file__).resolve().parent / "tool_proxy.py"
PROXY_PORT = 8000
DEFAULT_TIMEOUT_SEC = 6 * 3600  # well under E2B Pro's 24h cap; covers a full eval
PROXY_BACKEND_AUTO = "auto"
PROXY_BACKEND_OAI = "oai"
PROXY_BACKEND_SDK = "sdk"


@dataclass
class ProxySandbox:
    sandbox_id: str
    url: str  # public https URL, e.g. https://8000-<id>.e2b.app
    sandbox: AsyncSandbox


async def start_proxy_sandbox(
    *,
    tinker_api_key: str,
    model_ref: str,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    port: int = PROXY_PORT,
    access_key: str | None = None,
    proxy_backend: str = PROXY_BACKEND_AUTO,
) -> ProxySandbox:
    """Create the proxy sandbox, launch the detached proxy, wait until ready."""
    code = _PROXY_SCRIPT.read_text(encoding="utf-8")
    selected_backend = select_proxy_backend(model_ref, proxy_backend)
    template = None
    if selected_backend == PROXY_BACKEND_SDK:
        template = await asyncio.to_thread(ensure_proxy_template)
    try:
        sandbox = await AsyncSandbox.create(template=template, timeout=timeout_sec)
    except Exception:
        if selected_backend != PROXY_BACKEND_SDK:
            raise
        template = await asyncio.to_thread(ensure_proxy_template, force=True)
        sandbox = await AsyncSandbox.create(template=template, timeout=timeout_sec)
    await sandbox.files.write("/tmp/tool_proxy.py", code)
    envs = {
        "TINKER_API_KEY": tinker_api_key,
        "PORT": str(port),
        "PROXY_MODEL_REF": model_ref,
        "PROXY_BACKEND": selected_backend,
        # Keep the official proxy default unless a deliberately scaled local
        # experiment sets a smaller generation budget in its environment.
        "TINKER_PROXY_MAX_TOKENS": os.environ.get(
            "TINKER_PROXY_MAX_TOKENS", "4096"
        ),
    }
    if os.environ.get("TINKER_PROXY_RECOVER_LEGACY_TOOL_CALLS"):
        envs["TINKER_PROXY_RECOVER_LEGACY_TOOL_CALLS"] = os.environ[
            "TINKER_PROXY_RECOVER_LEGACY_TOOL_CALLS"
        ]
    if access_key:
        envs["PROXY_ACCESS_KEY"] = access_key
    # setsid + nohup + </dev/null: detach so the proxy outlives this connection.
    await sandbox.commands.run(
        "setsid nohup python3 /tmp/tool_proxy.py >/tmp/proxy.log 2>&1 </dev/null & echo detached",
        envs=envs,
    )
    url = f"https://{sandbox.get_host(port)}"
    handle = ProxySandbox(sandbox_id=sandbox.sandbox_id, url=url, sandbox=sandbox)
    # If readiness fails, kill the sandbox we just created so it does not leak
    # (and keep billing) until its timeout.
    try:
        await _wait_ready(url)
    except BaseException as exc:
        # Preserve the proxy's own startup error before destroying the failed
        # sandbox. The log contains service errors but not the API key, which is
        # supplied only through the process environment.
        try:
            result = await sandbox.commands.run(
                "tail -n 200 /tmp/proxy.log 2>/dev/null || true"
            )
            proxy_log = (result.stdout or result.stderr or "").strip()
        except Exception as log_exc:
            proxy_log = f"unable to read proxy log: {type(log_exc).__name__}: {log_exc}"
        await stop_proxy_sandbox(handle)
        if proxy_log:
            raise RuntimeError(f"{exc}\nproxy startup log:\n{proxy_log}") from exc
        raise
    return handle


def select_proxy_backend(model_ref: str, requested_backend: str = PROXY_BACKEND_AUTO) -> str:
    requested_backend = requested_backend.lower()
    if requested_backend not in {PROXY_BACKEND_AUTO, PROXY_BACKEND_OAI, PROXY_BACKEND_SDK}:
        raise ValueError("proxy_backend must be one of: auto, oai, sdk")
    if requested_backend != PROXY_BACKEND_AUTO:
        return requested_backend
    return PROXY_BACKEND_SDK


def clean_model_ref(model_ref: str) -> str:
    if model_ref.startswith("openai/"):
        return model_ref[len("openai/"):]
    return model_ref


async def _wait_ready(url: str, timeout_sec: int = 120) -> None:
    import time

    deadline = time.time() + timeout_sec

    def _probe() -> bool:
        try:
            with urllib.request.urlopen(url + "/v1/models", timeout=8) as resp:
                return resp.status == 200
        except Exception:
            return False

    while time.time() < deadline:
        if await asyncio.to_thread(_probe):
            return
        await asyncio.sleep(2)
    raise TimeoutError(f"proxy sandbox not ready: {url}")


async def keepalive(handle: ProxySandbox, timeout_sec: int = 3600) -> None:
    """Refresh the sandbox timeout (call periodically for very long evals)."""
    await handle.sandbox.set_timeout(timeout_sec)


async def stop_proxy_sandbox(handle: ProxySandbox) -> None:
    try:
        await handle.sandbox.kill()
    except Exception:
        try:
            await AsyncSandbox.kill(handle.sandbox_id)
        except Exception:
            pass
