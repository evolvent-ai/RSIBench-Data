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
    backend_api_key: str | None = None,
    tinker_api_key: str | None = None,
    model_ref: str,
    training_backend: str = "tinker",
    training_session_id: str | None = None,
    tokenizer_model: str | None = None,
    fireworks_serverless_base_url: str | None = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    port: int = PROXY_PORT,
    access_key: str | None = None,
    proxy_backend: str = PROXY_BACKEND_AUTO,
) -> ProxySandbox:
    """Create the proxy sandbox, launch the detached proxy, wait until ready."""
    api_key = backend_api_key or tinker_api_key
    if not api_key:
        raise ValueError("backend_api_key is required")
    if training_backend not in {"tinker", "fireworks"}:
        raise ValueError(f"unsupported training backend: {training_backend!r}")
    if training_backend == "fireworks" and not training_session_id:
        raise ValueError("training_session_id is required for Fireworks checkpoints")
    if training_backend == "fireworks" and not tokenizer_model:
        raise ValueError("tokenizer_model is required for Fireworks checkpoints")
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
        "TRAINING_BACKEND": training_backend,
        "PORT": str(port),
        "PROXY_MODEL_REF": model_ref,
        "PROXY_BACKEND": selected_backend,
    }
    if training_backend == "tinker":
        envs["TINKER_API_KEY"] = api_key
    else:
        envs["FIREWORKS_API_KEY"] = api_key
        assert training_session_id is not None
        assert tokenizer_model is not None
        envs["TRAINING_SESSION_ID"] = training_session_id
        envs["TOKENIZER_MODEL"] = tokenizer_model
        if fireworks_serverless_base_url:
            envs["FIREWORKS_SERVERLESS_BASE_URL"] = fireworks_serverless_base_url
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
    except BaseException:
        await stop_proxy_sandbox(handle)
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
