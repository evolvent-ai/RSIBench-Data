#!/usr/bin/env python3
"""OpenAI-compatible training-checkpoint proxy, designed to run inside E2B.

The proxy exposes /v1/chat/completions to Harbor benchmark agents and routes to
the selected backend's Tinker-compatible SamplingClient. This supports sampler
checkpoints and base model names, including base-model LoRA checkpoints whose
underlying base model is not accepted by the OpenAI-compatible chat shim.

Both paths pin the official eval decoding params. For tool-calling agents, they
also normalize OpenAI tool history into Qwen text and parse Qwen <tool_call>
output back into OpenAI tool_calls.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

TINKER_BASE = os.environ.get(
    "TINKER_OAI_BASE",
    "https://tinker.thinkingmachines.dev/services/tinker-prod/oai/api/v1",
)
TINKER_KEY = os.environ.get("TINKER_API_KEY", "")
FIREWORKS_KEY = os.environ.get("FIREWORKS_API_KEY", "")
TRAINING_BACKEND = os.environ.get("TRAINING_BACKEND", "tinker").strip().lower() or "tinker"
TRAINING_SESSION_ID = os.environ.get("TRAINING_SESSION_ID", "").strip()
TOKENIZER_MODEL = os.environ.get("TOKENIZER_MODEL", "").strip()
FIREWORKS_SERVERLESS_BASE_URL = os.environ.get(
    "FIREWORKS_SERVERLESS_BASE_URL",
    "https://api.fireworks.ai/training/v1/serverless",
).rstrip("/")
ACCESS_KEY = os.environ.get("PROXY_ACCESS_KEY")
PORT = int(os.environ.get("PORT", "8000"))
MODEL_REF = os.environ.get("PROXY_MODEL_REF", "").strip()
REQUESTED_BACKEND = os.environ.get("PROXY_BACKEND", "auto").strip().lower() or "auto"
MAX_CONTEXT_TOKENS = int(os.environ.get("TINKER_PROXY_MAX_CONTEXT_TOKENS", "65536"))
MAX_PROMPT_TOKENS = int(os.environ.get("TINKER_PROXY_MAX_PROMPT_TOKENS", "65000"))

# Fixed official eval decoding policy.
FIXED = {"max_tokens": 4096, "temperature": 1.0, "top_p": 0.95, "top_k": 20}

SPECIAL_TOKENS = ("<|im_end|>", "<|endoftext|>", "<|end|>")
TOOL_CALL_RE = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)
FUNCTION_RE = re.compile(r"<function=([A-Za-z0-9_.:-]+)>\s*(.*?)\s*</function>", re.DOTALL)
PARAMETER_RE = re.compile(r"<parameter=([A-Za-z0-9_.:-]+)>\s*(.*?)\s*</parameter>", re.DOTALL)


def clean_model_ref(model_ref: str) -> str:
    if model_ref.startswith("openai/"):
        return model_ref[len("openai/") :]
    return model_ref


def select_backend(model_ref: str, requested_backend: str = "auto") -> str:
    requested_backend = requested_backend.lower()
    if requested_backend not in {"auto", "oai", "sdk"}:
        raise ValueError("PROXY_BACKEND must be one of: auto, oai, sdk")
    if requested_backend != "auto":
        return requested_backend
    return "sdk"


def parse_qwen_tool_calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    for tok in SPECIAL_TOKENS:
        text = text.replace(tok, "")
    calls: list[dict[str, Any]] = []
    for tool_match in TOOL_CALL_RE.finditer(text):
        body = tool_match.group(1).strip()
        fn_matches = list(FUNCTION_RE.finditer(body))
        if fn_matches:
            for fn in fn_matches:
                name = fn.group(1).strip()
                args = {
                    pm.group(1).strip(): pm.group(2).strip()
                    for pm in PARAMETER_RE.finditer(fn.group(2))
                }
                if name:
                    calls.append({"name": name, "arguments": args})
            continue
        json_call = _parse_json_tool_call(body)
        if json_call:
            calls.append(json_call)
    content = TOOL_CALL_RE.sub("", text)
    content = content.replace("<think>", "").replace("</think>", "").strip()
    return content, calls


def _parse_json_tool_call(body: str) -> dict[str, Any] | None:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    fn = data.get("function") if isinstance(data.get("function"), dict) else data
    name = fn.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    return {"name": name.strip(), "arguments": _coerce_arguments(fn.get("arguments", {}))}


def _coerce_arguments(arguments: Any) -> dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            return {"input": arguments}
        return parsed if isinstance(parsed, dict) else {"input": parsed}
    return {"input": arguments}


def _stringify(content: Any) -> str:
    if isinstance(content, str):
        return content
    if content is None:
        return ""
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            else:
                parts.append(json.dumps(item))
        return "\n".join(parts)
    return json.dumps(content)


def _encode(tokenizer: Any, text: str) -> list[int]:
    try:
        return tokenizer.encode(text, add_special_tokens=False)
    except TypeError:
        return tokenizer.encode(text)


def _render_tool_call(tc: dict[str, Any]) -> str:
    fn = (tc.get("function") if isinstance(tc, dict) else None) or {}
    name = (fn.get("name") or "").strip()
    if not name:
        return ""
    args = fn.get("arguments", "{}")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {"input": args}
    lines = ["<tool_call>", f"<function={name}>"]
    for key, value in (args.items() if isinstance(args, dict) else []):
        rendered = value if isinstance(value, str) else json.dumps(value)
        lines += [f"<parameter={key}>", rendered, "</parameter>"]
    lines += ["</function>", "</tool_call>"]
    return "\n".join(lines)


def normalize_messages_for_qwen(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in messages:
        role = m.get("role")
        content = _stringify(m.get("content"))
        if role == "assistant" and m.get("tool_calls"):
            rendered = "\n".join(filter(None, (_render_tool_call(tc) for tc in m["tool_calls"])))
            content = (content + "\n" + rendered).strip()
            out.append({"role": "assistant", "content": content})
        elif role == "tool":
            out.append({"role": "user", "content": f"<tool_response>\n{content}\n</tool_response>"})
        else:
            out.append({"role": role, "content": content})
    return out


def fallback_render_prompt(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> str:
    parts = []
    if tools:
        parts.append(
            "Available tools/functions as JSON schema. If you need a tool, emit a tool call.\n"
            + json.dumps(tools)
        )
    for message in messages:
        role = message.get("role", "user")
        content = _stringify(message.get("content", ""))
        parts.append(f"<{role}>\n{content}\n</{role}>")
    parts.append("<assistant>\n")
    return "\n".join(parts)


def add_tool_calls_to_response(upstream: dict[str, Any], call_prefix: str = "call_proxy") -> dict[str, Any]:
    choice = upstream["choices"][0]
    message = choice.get("message", {})
    content = message.get("content") or ""
    text, calls = parse_qwen_tool_calls(content)
    message["content"] = text
    if calls:
        message["tool_calls"] = [
            {
                "id": f"{call_prefix}_{i}",
                "type": "function",
                "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])},
            }
            for i, c in enumerate(calls)
        ]
        choice["finish_reason"] = "tool_calls"
    choice["message"] = message
    return upstream


RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 4


def forward_to_tinker(payload: dict[str, Any]) -> dict[str, Any]:
    if not TINKER_KEY:
        raise RuntimeError("TINKER_API_KEY is required")
    data = json.dumps(payload).encode()
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {TINKER_KEY}",
        "user-agent": "curl/8.4.0",
    }
    last_exc: BaseException | None = None
    for attempt in range(MAX_ATTEMPTS):
        req = urllib.request.Request(TINKER_BASE + "/chat/completions", data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code in RETRY_STATUSES and attempt < MAX_ATTEMPTS - 1:
                last_exc = exc
            else:
                raise
        except urllib.error.URLError as exc:
            if attempt < MAX_ATTEMPTS - 1:
                last_exc = exc
            else:
                raise
        time.sleep(min(2**attempt, 8))
    raise last_exc or RuntimeError("forward_to_tinker exhausted retries")


class OaiBackend:
    name = "oai"

    def __init__(self, model_ref: str) -> None:
        self.model_ref = clean_model_ref(model_ref)

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload = dict(payload)
        model = clean_model_ref(str(payload.get("model", "")))
        payload["model"] = self.model_ref or model
        payload.update(FIXED)
        payload = {key: value for key, value in payload.items() if value is not None}
        payload.pop("stream", None)
        payload.pop("session_id", None)
        payload["messages"] = normalize_messages_for_qwen(payload.get("messages") or [])
        upstream = forward_to_tinker(payload)
        return add_tool_calls_to_response(upstream, call_prefix="call_proxy")


class SdkSamplingBackend:
    name = "sdk"

    def __init__(self, model_ref: str, training_backend: str = "tinker") -> None:
        self.model_ref = clean_model_ref(model_ref)
        self.training_backend = training_backend
        if not self.model_ref:
            raise ValueError("PROXY_MODEL_REF is required for SDK backend")
        import tinker
        from tinker import types

        self.types = types
        if training_backend == "fireworks":
            if not FIREWORKS_KEY:
                raise RuntimeError("FIREWORKS_API_KEY is required")
            if not TRAINING_SESSION_ID:
                raise RuntimeError("TRAINING_SESSION_ID is required for Fireworks sampler checkpoints")
            if not TOKENIZER_MODEL:
                raise RuntimeError("TOKENIZER_MODEL is required for Fireworks sampler checkpoints")
            from fireworks.training.sdk import FiretitanServiceClient
            from transformers import AutoTokenizer

            self.tokenizer = AutoTokenizer.from_pretrained(
                TOKENIZER_MODEL,
                trust_remote_code=True,
            )
            self.service_client = FiretitanServiceClient(
                api_key=FIREWORKS_KEY,
                base_url=FIREWORKS_SERVERLESS_BASE_URL,
                session_id=TRAINING_SESSION_ID,
                user_metadata={"purpose": "rsibench-data-e2b-proxy"},
            )
            self.sampling_client = self.service_client.create_sampling_client(
                model_path=self.model_ref,
                tokenizer=self.tokenizer,
            )
        elif training_backend == "tinker":
            self.service_client = tinker.ServiceClient(
                user_metadata={"purpose": "rsibench-data-e2b-proxy"}
            )
            if self.model_ref.startswith("tinker://"):
                self.sampling_client = self.service_client.create_sampling_client(
                    model_path=self.model_ref
                )
            else:
                self.sampling_client = self.service_client.create_sampling_client(
                    base_model=self.model_ref
                )
            self.tokenizer = self.sampling_client.get_tokenizer()
        else:
            raise ValueError(f"unsupported training backend: {training_backend!r}")

    def render_prompt(self, payload: dict[str, Any]) -> str:
        messages = normalize_messages_for_qwen(payload.get("messages") or [])
        tools = payload.get("tools") or []
        try:
            kwargs: dict[str, Any] = {"tokenize": False, "add_generation_prompt": True}
            if tools:
                kwargs["tools"] = tools
            return self.tokenizer.apply_chat_template(messages, **kwargs)
        except Exception:
            return fallback_render_prompt(messages, tools)

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        token_ids = _encode(self.tokenizer, self.render_prompt(payload))
        max_tokens = int(FIXED["max_tokens"])
        allowed_prompt = max(1, min(MAX_PROMPT_TOKENS, MAX_CONTEXT_TOKENS - max_tokens))
        if len(token_ids) > allowed_prompt:
            token_ids = token_ids[-allowed_prompt:]

        params = self.types.SamplingParams(
            max_tokens=max_tokens,
            temperature=float(FIXED["temperature"]),
            top_p=float(FIXED["top_p"]),
            top_k=int(FIXED["top_k"]),
            stop=payload.get("stop"),
        )
        started = time.time()
        result = self.sampling_client.sample(
            prompt=self.types.ModelInput.from_ints(token_ids),
            sampling_params=params,
            num_samples=1,
        ).result()
        seq = result.sequences[0]
        output_tokens = list(seq.tokens)
        raw_text = self.tokenizer.decode(output_tokens)
        content, calls = parse_qwen_tool_calls(raw_text)
        message: dict[str, Any] = {"role": "assistant", "content": content}
        finish_reason = "stop" if getattr(seq, "stop_reason", None) != "length" else "length"
        if calls:
            message["tool_calls"] = [
                {
                    "id": f"call_sdk_{int(started * 1000)}_{i}",
                    "type": "function",
                    "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])},
                }
                for i, c in enumerate(calls)
            ]
            finish_reason = "tool_calls"

        now = int(time.time())
        return {
            "id": f"chatcmpl-tinker-sdk-{now}-{int(started * 1000) % 100000}",
            "object": "chat.completion",
            "created": now,
            "model": self.model_ref,
            "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
            "usage": {
                "prompt_tokens": len(token_ids),
                "completion_tokens": len(output_tokens),
                "total_tokens": len(token_ids) + len(output_tokens),
            },
        }


def create_backend() -> OaiBackend | SdkSamplingBackend:
    model_ref = clean_model_ref(MODEL_REF)
    backend_name = select_backend(model_ref, REQUESTED_BACKEND)
    if TRAINING_BACKEND == "fireworks" and backend_name != "sdk":
        raise ValueError("Fireworks serverless training checkpoints require PROXY_BACKEND=sdk")
    if backend_name == "oai":
        backend: OaiBackend | SdkSamplingBackend = OaiBackend(model_ref)
    else:
        backend = SdkSamplingBackend(model_ref, training_backend=TRAINING_BACKEND)
    print(
        f"tool-proxy training_backend={TRAINING_BACKEND} backend={backend.name} "
        f"model_ref={model_ref or '<request-model>'}",
        flush=True,
    )
    return backend


class Handler(BaseHTTPRequestHandler):
    backend: OaiBackend | SdkSamplingBackend

    def _send(self, code: int, obj: dict[str, Any]) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.rstrip("/").endswith("/models"):
            model_id = getattr(self.backend, "model_ref", None) or "training-proxy"
            self._send(
                200,
                {
                    "object": "list",
                    "data": [
                        {
                            "id": model_id,
                            "object": "model",
                            "owned_by": TRAINING_BACKEND,
                            "proxy_backend": getattr(self.backend, "name", "unknown"),
                        }
                    ],
                },
            )
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if ACCESS_KEY and self.headers.get("authorization", "") != f"Bearer {ACCESS_KEY}":
            self._send(401, {"error": "unauthorized"})
            return
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self._send(404, {"error": "only /v1/chat/completions is supported"})
            return
        length = int(self.headers.get("content-length", 0))
        try:
            payload = json.loads(self.rfile.read(length)) if length else {}
        except json.JSONDecodeError as exc:
            self._send(400, {"error": f"invalid JSON: {exc}"})
            return
        if payload.get("stream"):
            self._send(400, {"error": "stream=true is not supported"})
            return
        try:
            response = self.backend.complete(payload)
        except urllib.error.HTTPError as exc:
            self._send(exc.code, {"error": exc.read().decode()[:500]})
            return
        except Exception as exc:
            self._send(502, {"error": f"{type(exc).__name__}: {exc}"})
            return
        self._send(200, response)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


if __name__ == "__main__":
    if TRAINING_BACKEND == "tinker" and not TINKER_KEY:
        raise SystemExit("TINKER_API_KEY is required")
    if TRAINING_BACKEND == "fireworks" and not FIREWORKS_KEY:
        raise SystemExit("FIREWORKS_API_KEY is required")
    if TRAINING_BACKEND not in {"tinker", "fireworks"}:
        raise SystemExit(f"unsupported TRAINING_BACKEND={TRAINING_BACKEND!r}")
    Handler.backend = create_backend()
    print(f"tool-proxy listening on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
