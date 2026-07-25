#!/usr/bin/env python3
"""Small local Responses API proxy for Codex data-agent runs.

Codex custom model providers speak the OpenAI Responses wire API. Some
OpenAI-compatible gateways, especially Azure-backed ones, require query
parameters such as ``api-version`` on every Responses request. This proxy keeps
those gateway details out of the Codex command line while still using the
repo-local Codex credentials loaded by the runner.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socketserver
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

try:
    from runner.lib.env_loader import load_repo_env
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from runner.lib.env_loader import load_repo_env


DEFAULT_API_VERSION = "2025-04-01-preview"
DEFAULT_TIMEOUT_SEC = 600
DISABLE_API_VERSION_VALUES = {"", "0", "false", "none", "off"}


def responses_url(base_url: str, request_path: str, request_query: str, api_version: str | None) -> str:
    """Build the upstream URL for a proxied request."""
    base = base_url.rstrip("/")
    parsed = urllib.parse.urlparse(request_path)
    path = parsed.path
    if base.endswith("/v1") and path.startswith("/v1/"):
        path = path[len("/v1") :]
    query_pairs = urllib.parse.parse_qsl(request_query or parsed.query, keep_blank_values=True)
    if path.endswith("/responses") and api_version and not any(key == "api-version" for key, _ in query_pairs):
        query_pairs.append(("api-version", api_version))
    query = urllib.parse.urlencode(query_pairs)
    return f"{base}{path}" + (f"?{query}" if query else "")


def model_list_response(model: str) -> dict[str, Any]:
    now = int(time.time())
    return {
        "object": "list",
        "data": [
            {
                "id": model,
                "object": "model",
                "created": now,
                "owned_by": "rsibench-data",
            }
        ],
    }


class ThreadingHTTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


def make_handler(
    *,
    target_base_url: str,
    api_key: str,
    api_version: str | None,
    model: str,
    timeout_sec: int,
    verbose: bool,
) -> type[BaseHTTPRequestHandler]:
    class CodexResponsesProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            if verbose:
                print(fmt % args, file=sys.stderr, flush=True)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path.rstrip("/") == "/v1/models":
                self.write_json(200, model_list_response(model))
                return
            self.write_json(404, {"error": {"message": f"unsupported path: {parsed.path}"}})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path.rstrip("/") != "/v1/responses":
                self.write_json(404, {"error": {"message": f"unsupported path: {parsed.path}"}})
                return

            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length)
            upstream_url = responses_url(target_base_url, parsed.path, parsed.query, api_version)
            headers = {
                "content-type": self.headers.get("content-type", "application/json"),
                "authorization": f"Bearer {api_key}",
            }
            accept = self.headers.get("accept")
            if accept:
                headers["accept"] = accept

            request = urllib.request.Request(upstream_url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=timeout_sec) as response:
                    self.send_response(response.status)
                    self.send_header("content-type", response.headers.get("content-type", "application/octet-stream"))
                    self.send_header("connection", "close")
                    self.end_headers()
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
            except urllib.error.HTTPError as exc:
                error_body = exc.read()
                self.send_response(exc.code)
                self.send_header("content-type", exc.headers.get("content-type", "application/json"))
                self.send_header("connection", "close")
                self.end_headers()
                self.wfile.write(error_body)
            except Exception as exc:
                self.write_json(502, {"error": {"message": str(exc)}})

        def write_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.send_header("connection", "close")
            self.end_headers()
            self.wfile.write(body)

    return CodexResponsesProxyHandler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--ready-file", type=Path)
    parser.add_argument("--target-base-url", default=os.environ.get("CODEX_BASE_URL"))
    parser.add_argument("--api-key-env", default="CODEX_API_KEY")
    parser.add_argument("--api-version", default=os.environ.get("CODEX_RESPONSES_API_VERSION", DEFAULT_API_VERSION))
    parser.add_argument("--model", default=os.environ.get("DATA_AGENT_MODEL") or os.environ.get("CODEX_MODEL") or "gpt-5.5")
    parser.add_argument("--timeout-sec", type=int, default=DEFAULT_TIMEOUT_SEC)
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def main() -> int:
    load_repo_env(override=False)
    args = parse_args()
    if not args.target_base_url:
        raise SystemExit("CODEX_BASE_URL is required")
    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise SystemExit(f"{args.api_key_env} is required")
    api_version = None if args.api_version.lower() in DISABLE_API_VERSION_VALUES else args.api_version

    handler = make_handler(
        target_base_url=args.target_base_url,
        api_key=api_key,
        api_version=api_version,
        model=args.model,
        timeout_sec=args.timeout_sec,
        verbose=args.verbose,
    )
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        host, port = server.server_address
        if args.ready_file:
            args.ready_file.parent.mkdir(parents=True, exist_ok=True)
            args.ready_file.write_text(
                f"CODEX_RESPONSES_PROXY_URL=http://{host}:{port}/v1\n",
                encoding="utf-8",
            )
        print(f"codex_responses_proxy=http://{host}:{port}/v1", flush=True)

        def stop(_signum: int, _frame: Any) -> None:
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, stop)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
