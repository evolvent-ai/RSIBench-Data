#!/usr/bin/env python3
"""Train a LoRA adapter with a Tinker-compatible backend and save sampler weights."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import tinker
from tinker import types
from transformers import AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pricing import price_per_1m


TRAINING_BACKENDS = ("tinker", "fireworks")
DEFAULT_FIREWORKS_SERVERLESS_BASE_URL = "https://api.fireworks.ai/training/v1/serverless"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--model", default="Qwen/Qwen3.5-35B-A3B-Base")
    parser.add_argument(
        "--training-model",
        help=(
            "Provider-specific base model identifier. Defaults to --model; "
            "Fireworks expects accounts/<account>/models/<model>."
        ),
    )
    parser.add_argument(
        "--tokenizer-model",
        help="Hugging Face tokenizer identifier. Defaults to --model.",
    )
    parser.add_argument(
        "--training-backend",
        choices=TRAINING_BACKENDS,
        default=os.environ.get("TRAINING_BACKEND", "tinker"),
    )
    parser.add_argument(
        "--training-base-url",
        default=os.environ.get("FIREWORKS_SERVERLESS_BASE_URL", DEFAULT_FIREWORKS_SERVERLESS_BASE_URL),
    )
    parser.add_argument("--train-data", required=True)
    parser.add_argument("--output", required=True, help="Path to write training metadata JSON.")
    parser.add_argument("--max-steps", type=int, default=1)
    parser.add_argument("--max-length", type=int, default=65536)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=1)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=0.0)
    parser.add_argument("--grad-clip-norm", type=float, default=0.0)
    parser.add_argument("--lora-rank", type=int, default=8)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-records", type=int, default=0)
    parser.add_argument("--train-on-all-assistant", action="store_true")
    parser.add_argument("--save-name", default=None)
    parser.add_argument("--save-ttl-seconds", type=int, default=0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    api_key = training_api_key(args.training_backend)
    if args.max_steps < 1:
        raise SystemExit("--max-steps must be >= 1")
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be >= 1")
    if args.gradient_accumulation_steps < 1:
        raise SystemExit("--gradient-accumulation-steps must be >= 1")

    training_model = getattr(args, "training_model", None) or args.model
    tokenizer_model = getattr(args, "tokenizer_model", None) or args.model
    validate_training_configuration(
        backend=args.training_backend,
        training_model=training_model,
        tokenizer_model=tokenizer_model,
    )

    # Validate provider accounting before constructing the service client. A
    # Fireworks service client can create a paid remote training session, so a
    # missing/invalid rate must fail before any provider-side work starts.
    price_per_1m(
        args.model,
        "train",
        backend=args.training_backend,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    service_client = create_service_client(
        backend=args.training_backend,
        api_key=api_key,
        base_url=args.training_base_url,
        user_metadata={"purpose": "rsibench-data-train", "run_id": args.run_id},
    )
    training_client = service_client.create_lora_training_client(
        base_model=training_model,
        rank=args.lora_rank,
        seed=args.seed,
    )
    tokenizer = get_training_tokenizer(
        training_client,
        backend=args.training_backend,
        tokenizer_model=tokenizer_model,
    )
    raw_records = read_jsonl(Path(args.train_data), max_records=args.max_records)
    examples, skipped = build_tinker_data(
        raw_records,
        tokenizer,
        max_length=args.max_length,
        train_on_all_assistant=args.train_on_all_assistant,
    )
    if not examples:
        raise SystemExit("no trainable examples after tokenization/filtering")

    adam = types.AdamParams(
        learning_rate=args.learning_rate,
        weight_decay=args.weight_decay,
        grad_clip_norm=args.grad_clip_norm,
    )
    step_metrics: list[dict[str, Any]] = []
    cursor = 0
    processed_tokens = 0
    started_at = int(time.time())

    for step in range(1, args.max_steps + 1):
        accum_metrics: list[dict[str, Any]] = []
        for _ in range(args.gradient_accumulation_steps):
            batch_examples = []
            for _ in range(args.batch_size):
                example = examples[cursor % len(examples)]
                cursor += 1
                batch_examples.append(example)
                processed_tokens += example["sequence_tokens"]
            future = training_client.forward_backward(
                [item["datum"] for item in batch_examples],
                "cross_entropy",
            )
            result = future.result()
            accum_metrics.append(
                {
                    "loss": json_safe(getattr(result, "loss", None)),
                    "metrics": json_safe(getattr(result, "metrics", None)),
                    "batch_examples": len(batch_examples),
                    "batch_tokens": sum(item["sequence_tokens"] for item in batch_examples),
                }
            )
        optim_result = training_client.optim_step(adam).result()
        step_metrics.append(
            {
                "step": step,
                "forward_backward": accum_metrics,
                "optim_metrics": json_safe(getattr(optim_result, "metrics", None)),
            }
        )
        write_metadata(
            output_path,
            args=args,
            status="training",
            started_at=started_at,
            finished_at=None,
            model_path=None,
            raw_records=len(raw_records),
            train_examples=len(examples),
            skipped_examples=skipped,
            processed_tokens=processed_tokens,
            step_metrics=step_metrics,
        )

    save_name = args.save_name or f"rsibench-data-{safe_name(args.run_id)}-{int(time.time())}"
    if args.training_backend == "fireworks":
        save_name = fireworks_checkpoint_name(save_name)
    ttl_seconds = args.save_ttl_seconds if args.save_ttl_seconds > 0 else None
    save_result = training_client.save_weights_for_sampler(save_name, ttl_seconds=ttl_seconds).result()
    finished_at = int(time.time())
    write_metadata(
        output_path,
        args=args,
        status="completed",
        started_at=started_at,
        finished_at=finished_at,
        model_path=save_result.path,
        training_session_id=getattr(service_client, "training_session_id", None),
        tokenizer_model=getattr(tokenizer, "name_or_path", None) or tokenizer_model,
        raw_records=len(raw_records),
        train_examples=len(examples),
        skipped_examples=skipped,
        processed_tokens=processed_tokens,
        step_metrics=step_metrics,
    )
    print(output_path)
    print(json.dumps(json.loads(output_path.read_text(encoding="utf-8")), indent=2))
    return 0


def training_api_key(backend: str) -> str:
    env_name = "FIREWORKS_API_KEY" if backend == "fireworks" else "TINKER_API_KEY"
    value = os.environ.get(env_name)
    if not value:
        raise SystemExit(f"{env_name} is required for training backend {backend!r}")
    return value


def validate_training_configuration(
    *,
    backend: str,
    training_model: str,
    tokenizer_model: str,
) -> None:
    if backend == "tinker":
        return
    if backend != "fireworks":
        raise ValueError(f"unsupported training backend: {backend!r}")
    if not re.fullmatch(r"accounts/[^/]+/models/[^/]+", training_model):
        raise SystemExit(
            "Fireworks --training-model must use accounts/<account>/models/<model>; "
            "keep --model as the matching Hugging Face identifier"
        )
    if re.fullmatch(r"accounts/[^/]+/models/[^/]+", tokenizer_model):
        raise SystemExit(
            "Fireworks --tokenizer-model must be a Hugging Face tokenizer identifier or local path"
        )


def create_service_client(
    *,
    backend: str,
    api_key: str,
    base_url: str,
    user_metadata: dict[str, str],
) -> Any:
    if backend == "tinker":
        return tinker.ServiceClient(user_metadata=user_metadata)
    if backend == "fireworks":
        try:
            from fireworks.training.sdk import FiretitanServiceClient
        except ImportError as exc:
            raise SystemExit(
                "Fireworks training backend requires `pip install 'fireworks-ai[training]>=1.2.9'`"
            ) from exc
        return FiretitanServiceClient(
            api_key=api_key,
            base_url=base_url,
            user_metadata=user_metadata,
        )
    raise ValueError(f"unsupported training backend: {backend!r}")


def get_training_tokenizer(
    training_client: Any,
    *,
    backend: str,
    tokenizer_model: str,
) -> Any:
    if backend == "tinker":
        return training_client.get_tokenizer()
    if backend == "fireworks":
        return AutoTokenizer.from_pretrained(tokenizer_model, trust_remote_code=True)
    raise ValueError(f"unsupported training backend: {backend!r}")


def read_jsonl(path: Path, max_records: int = 0) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{line_no}: invalid JSON: {exc}") from exc
            if not isinstance(record, dict):
                raise SystemExit(f"{path}:{line_no}: record must be an object")
            records.append(record)
            if max_records and len(records) >= max_records:
                break
    return records


def build_tinker_data(
    records: list[dict[str, Any]],
    tokenizer: Any,
    *,
    max_length: int,
    train_on_all_assistant: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    examples: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for record_index, record in enumerate(records):
        messages = record.get("messages")
        if not isinstance(messages, list):
            skipped.append({"record_index": record_index, "reason": "missing messages"})
            continue
        assistant_indexes = [
            index
            for index, message in enumerate(messages)
            if isinstance(message, dict)
            and message.get("role") == "assistant"
            and message.get("loss", True) is not False
            and isinstance(message.get("content"), str)
            and message.get("content", "").strip()
        ]
        if not assistant_indexes:
            skipped.append({"record_index": record_index, "reason": "no trainable assistant message"})
            continue
        selected_indexes = assistant_indexes if train_on_all_assistant else [assistant_indexes[-1]]
        for assistant_index in selected_indexes:
            try:
                example = build_one_example(
                    messages,
                    assistant_index=assistant_index,
                    tokenizer=tokenizer,
                    max_length=max_length,
                )
            except ValueError as exc:
                skipped.append(
                    {
                        "record_index": record_index,
                        "assistant_index": assistant_index,
                        "reason": str(exc),
                    }
                )
                continue
            examples.append(example)
    return examples, skipped


def build_one_example(
    messages: list[Any],
    *,
    assistant_index: int,
    tokenizer: Any,
    max_length: int,
) -> dict[str, Any]:
    prefix_messages = clean_messages(messages[:assistant_index])
    full_messages = clean_messages(messages[: assistant_index + 1])
    assistant = full_messages[-1]
    if assistant.get("role") != "assistant":
        raise ValueError("selected message is not assistant")

    prefix_text = render_chat(tokenizer, prefix_messages, add_generation_prompt=True)
    full_text = render_chat(tokenizer, full_messages, add_generation_prompt=False)
    prefix_tokens = encode(tokenizer, prefix_text)
    full_tokens = encode(tokenizer, full_text)

    if full_tokens[: len(prefix_tokens)] == prefix_tokens and len(full_tokens) > len(prefix_tokens):
        target_tokens = full_tokens[len(prefix_tokens) :]
    else:
        target_text = str(assistant["content"]).strip()
        if tokenizer.eos_token:
            target_text += tokenizer.eos_token
        target_tokens = encode(tokenizer, target_text)

    if not prefix_tokens:
        raise ValueError("empty prompt tokens")
    if not target_tokens:
        raise ValueError("empty target tokens")
    if len(target_tokens) >= max_length:
        raise ValueError(f"target length {len(target_tokens)} exceeds max_length {max_length}")
    max_prompt_len = max_length - len(target_tokens)
    if len(prefix_tokens) > max_prompt_len:
        prefix_tokens = prefix_tokens[-max_prompt_len:]

    all_tokens = prefix_tokens + target_tokens
    if len(all_tokens) < 2:
        raise ValueError("example must contain at least two tokens")

    model_input_tokens = all_tokens[:-1]
    loss_target_tokens = all_tokens[1:]
    weights = [
        1.0 if target_index + 1 >= len(prefix_tokens) else 0.0
        for target_index in range(len(loss_target_tokens))
    ]

    datum = types.Datum(
        model_input=types.ModelInput.from_ints(model_input_tokens),
        loss_fn_inputs={
            "target_tokens": loss_target_tokens,
            "weights": weights,
        },
    )
    return {
        "datum": datum,
        "prompt_tokens": len(prefix_tokens),
        "trainable_tokens": int(sum(weights)),
        "model_input_tokens": len(model_input_tokens),
        "loss_target_tokens": len(loss_target_tokens),
        "sequence_tokens": len(model_input_tokens),
    }


def clean_messages(messages: list[Any]) -> list[dict[str, str]]:
    cleaned: list[dict[str, str]] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        if role not in {"system", "user", "assistant", "tool"}:
            continue
        if not isinstance(content, str):
            content = "" if content is None else json.dumps(content, ensure_ascii=False)
        cleaned.append({"role": role, "content": content})
    return cleaned


def render_chat(tokenizer: Any, messages: list[dict[str, str]], *, add_generation_prompt: bool) -> str:
    try:
        return tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=add_generation_prompt,
        )
    except Exception:
        parts = []
        for message in messages:
            parts.append(f"<{message['role']}>\n{message['content']}\n</{message['role']}>")
        if add_generation_prompt:
            parts.append("<assistant>\n")
        return "\n".join(parts)


def encode(tokenizer: Any, text: str) -> list[int]:
    try:
        return tokenizer.encode(text, add_special_tokens=False)
    except TypeError:
        return tokenizer.encode(text)


def write_metadata(
    path: Path,
    *,
    args: argparse.Namespace,
    status: str,
    started_at: int,
    finished_at: int | None,
    model_path: str | None,
    training_session_id: str | None = None,
    tokenizer_model: str | None = None,
    raw_records: int,
    train_examples: int,
    skipped_examples: list[dict[str, Any]],
    processed_tokens: int,
    step_metrics: list[dict[str, Any]],
) -> None:
    train_usd_per_1m = price_per_1m(
        args.model,
        "train",
        backend=args.training_backend,
    )
    metadata = {
        "status": status,
        "run_id": args.run_id,
        "base_model": args.model,
        "model_path": model_path,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_sec": None if finished_at is None else max(0, finished_at - started_at),
        "train_data": args.train_data,
        "raw_records": raw_records,
        "train_examples": train_examples,
        "skipped_examples": skipped_examples,
        "max_steps": args.max_steps,
        "max_length": args.max_length,
        "batch_size": args.batch_size,
        "gradient_accumulation_steps": args.gradient_accumulation_steps,
        "learning_rate": args.learning_rate,
        "weight_decay": args.weight_decay,
        "grad_clip_norm": args.grad_clip_norm,
        "lora_rank": args.lora_rank,
        "seed": args.seed,
        "processed_train_tokens": processed_tokens,
        "train_usd_per_1m_tokens": train_usd_per_1m,
        "estimated_train_usd": processed_tokens / 1_000_000 * train_usd_per_1m,
        "step_metrics": step_metrics,
    }
    if args.training_backend == "fireworks":
        metadata.update(
            {
                "training_backend": args.training_backend,
                "training_base_url": args.training_base_url,
                "training_session_id": training_session_id,
                "tokenizer_model": tokenizer_model,
                "training_model": getattr(args, "training_model", None) or args.model,
            }
        )
    path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return cleaned or "run"


def fireworks_checkpoint_name(value: str, max_length: int = 54) -> str:
    """Return a DNS label with room for FireTitan's ``-<session_id>`` suffix."""
    cleaned = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-") or "run"
    if len(cleaned) <= max_length:
        return cleaned
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    prefix = cleaned[: max_length - len(digest) - 1].rstrip("-")
    return f"{prefix}-{digest}"


def json_safe(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    return str(value)


if __name__ == "__main__":
    raise SystemExit(main())
