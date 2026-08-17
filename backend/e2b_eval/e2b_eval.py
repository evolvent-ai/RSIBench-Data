"""End-to-end E2B eval: serve a Tinker model via a proxy sandbox, run a Harbor
benchmark eval in E2B task sandboxes, and read Harbor results.

Flow (all verified end-to-end):
    start proxy sandbox (tool_proxy.py, get_host public URL)
      -> Harbor Job (env=E2B), configured agent points at the proxy URL
      -> proxy calls Tinker and normalizes tool calls when needed
      -> read Harbor JobResult score / infra-error diagnostics
      -> stop proxy sandbox
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harbor import Job, JobConfig
from harbor.models.environment_type import EnvironmentType
from harbor.models.job.config import DatasetConfig
from harbor.models.trial.config import AgentConfig, EnvironmentConfig

from backend.e2b_eval import e2b_proxy_manager

# Fixed official eval shape (not data-agent knobs).
DATASET = "swe-bench/swe-bench-verified"
AGENT_NAME = "mini-swe-agent"
MINI_SWE_AGENT_IMPORT_PATH = "backend.e2b_eval.mini_swe_agent_pinned:MiniSweAgentPinned"
MINI_SWE_AGENT_VERSION = "2.4.5"
AGENT_CONFIG_PROFILE_MINI_SWE = "mini_swe_agent"
AGENT_CONFIG_PROFILE_TERMINUS_2 = "terminus_2"
AGENT_CONFIG_PROFILE = AGENT_CONFIG_PROFILE_MINI_SWE
OFFICIAL_N_TASKS = 100
OFFICIAL_N_CONCURRENT = 32
OFFICIAL_STEP_LIMIT = 200
TINKER_PROXY_MAX_CONTEXT_TOKENS = 65536
TINKER_PROXY_MAX_TOKENS = 4096


def build_dataset_config(harbor_dataset: str, n_tasks: int) -> DatasetConfig:
    dataset_path = Path(harbor_dataset).expanduser()
    if dataset_path.exists():
        return DatasetConfig(path=dataset_path, n_tasks=n_tasks)
    return DatasetConfig(name=harbor_dataset, n_tasks=n_tasks)


def write_mini_swe_config(path: Path, api_base: str, step_limit: int = OFFICIAL_STEP_LIMIT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "agent:\n"
        f"  step_limit: {step_limit}\n"
        "model:\n"
        "  model_kwargs:\n"
        f'    api_base: "{api_base}"\n',
        encoding="utf-8",
    )
    return path


def write_agent_config(
    path: Path,
    api_base: str,
    *,
    profile: str = AGENT_CONFIG_PROFILE,
    step_limit: int = OFFICIAL_STEP_LIMIT,
) -> Path:
    if profile != AGENT_CONFIG_PROFILE_MINI_SWE:
        raise ValueError(f"unsupported Harbor agent config profile: {profile}")
    return write_mini_swe_config(path, api_base, step_limit)


def tinker_model_info() -> dict[str, int | float]:
    return {
        "max_input_tokens": TINKER_PROXY_MAX_CONTEXT_TOKENS,
        "max_output_tokens": TINKER_PROXY_MAX_TOKENS,
        "input_cost_per_token": 0.0,
        "output_cost_per_token": 0.0,
    }


def build_agent_config(
    *,
    harbor_agent: str,
    model_path: str,
    api_base: str,
    config_path: Path,
    agent_config_profile: str,
    step_limit: int,
    access_key: str | None,
) -> AgentConfig:
    """Build Harbor AgentConfig for a supported benchmark eval agent."""
    model_name = f"openai/{model_path}"
    api_key = access_key or "dummy"
    if access_key:
        os.environ["OPENAI_API_KEY"] = access_key
    else:
        os.environ.setdefault("OPENAI_API_KEY", api_key)

    if agent_config_profile == AGENT_CONFIG_PROFILE_MINI_SWE:
        write_agent_config(
            config_path,
            api_base,
            profile=agent_config_profile,
            step_limit=step_limit,
        )
        return AgentConfig(
            import_path=MINI_SWE_AGENT_IMPORT_PATH,
            model_name=model_name,
            kwargs={"config_file": str(config_path), "version": MINI_SWE_AGENT_VERSION},
        )

    if agent_config_profile == AGENT_CONFIG_PROFILE_TERMINUS_2:
        return AgentConfig(
            name=harbor_agent,
            model_name=model_name,
            kwargs={
                "api_base": api_base,
                "parser_name": "json",
                "temperature": 1.0,
                "max_turns": step_limit,
                "suppress_max_turns_warning": True,
                "model_info": tinker_model_info(),
                "llm_kwargs": {"api_key": api_key},
                "llm_call_kwargs": {"max_tokens": TINKER_PROXY_MAX_TOKENS},
            },
        )

    raise ValueError(f"unsupported Harbor agent config profile: {agent_config_profile}")


def build_job_config(
    *,
    job_name: str,
    jobs_dir: Path,
    model_path: str,
    proxy_url: str,
    config_path: Path,
    harbor_dataset: str = DATASET,
    harbor_agent: str = AGENT_NAME,
    agent_config_profile: str = AGENT_CONFIG_PROFILE,
    n_tasks: int = OFFICIAL_N_TASKS,
    n_concurrent: int = OFFICIAL_N_CONCURRENT,
    n_attempts: int = 1,
    step_limit: int = OFFICIAL_STEP_LIMIT,
    access_key: str | None = None,
    task_sandbox_timeout_sec: int | None = None,
) -> JobConfig:
    """E2B JobConfig whose agent talks to the proxy sandbox."""
    agent_config = build_agent_config(
        harbor_agent=harbor_agent,
        model_path=model_path,
        api_base=f"{proxy_url}/v1",
        config_path=config_path,
        agent_config_profile=agent_config_profile,
        step_limit=step_limit,
        access_key=access_key,
    )
    if task_sandbox_timeout_sec is None:
        environment = EnvironmentConfig(type=EnvironmentType.E2B, delete=True)
    else:
        environment = EnvironmentConfig(
            import_path=(
                "backend.e2b_eval.hobby_e2b_environment:HobbyE2BEnvironment"
            ),
            delete=True,
            kwargs={"sandbox_timeout_sec": task_sandbox_timeout_sec},
        )
    return JobConfig(
        job_name=job_name,
        jobs_dir=jobs_dir,
        n_attempts=n_attempts,
        n_concurrent_trials=n_concurrent,
        quiet=True,
        agents=[agent_config],
        datasets=[build_dataset_config(harbor_dataset, n_tasks)],
        environment=environment,
    )


@dataclass
class EvalScores:
    harbor_score: float         # Harbor metrics[0].mean as reported by Harbor
    n_total: int
    n_harbor_errors: int
    harbor_error_trials: dict[str, list[str]] = field(default_factory=dict)
    tokens_in: int | None = None
    tokens_out: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "harbor_score": self.harbor_score,
            "n_total": self.n_total,
            "n_harbor_errors": self.n_harbor_errors,
            "harbor_error_trials": self.harbor_error_trials,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
        }


def extract_scores(result: Any) -> EvalScores:
    """Read Harbor score and diagnostics from a Harbor JobResult."""
    stats = result.stats
    n_total = result.n_total_trials
    ev = next(iter(stats.evals.values())) if stats.evals else None

    harbor_score = 0.0
    harbor_error_trials: dict[str, list[str]] = {}

    if ev is not None:
        if ev.metrics:
            harbor_score = float(ev.metrics[0].get("mean", 0.0))
        harbor_error_trials = {k: list(v) for k, v in ev.exception_stats.items() if v}

    harbor_error_set = {t for trials in harbor_error_trials.values() for t in trials}
    n_harbor_errors = len(harbor_error_set)

    return EvalScores(
        harbor_score=harbor_score,
        n_total=n_total,
        n_harbor_errors=n_harbor_errors,
        harbor_error_trials=harbor_error_trials,
        tokens_in=getattr(stats, "n_input_tokens", None),
        tokens_out=getattr(stats, "n_output_tokens", None),
    )


async def run_e2b_eval(
    *,
    model_path: str,
    tinker_api_key: str,
    jobs_dir: str | Path,
    harbor_dataset: str = DATASET,
    harbor_agent: str = AGENT_NAME,
    agent_config_profile: str = AGENT_CONFIG_PROFILE,
    n_tasks: int = OFFICIAL_N_TASKS,
    n_concurrent: int = OFFICIAL_N_CONCURRENT,
    n_attempts: int = 1,
    step_limit: int = OFFICIAL_STEP_LIMIT,
    proxy_timeout_sec: int = e2b_proxy_manager.DEFAULT_TIMEOUT_SEC,
    proxy_backend: str = e2b_proxy_manager.PROXY_BACKEND_AUTO,
    task_sandbox_timeout_sec: int | None = None,
) -> tuple[EvalScores, str]:
    """Run a full eval; returns (scores, proxy_url). Proxy sandbox is always cleaned up."""
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    access_key = secrets.token_hex(16)
    proxy = await e2b_proxy_manager.start_proxy_sandbox(
        tinker_api_key=tinker_api_key,
        model_ref=model_path,
        timeout_sec=proxy_timeout_sec,
        access_key=access_key,
        proxy_backend=proxy_backend,
    )
    try:
        cfg = build_job_config(
            job_name=jobs_dir.name,
            # harbor writes <run-dir>/harbor/jobs/<job>/result.json, matching the
            # glob in runner/lib/update_budget_state.py (run_dir/harbor/jobs/*).
            jobs_dir=jobs_dir / "harbor" / "jobs",
            model_path=model_path,
            proxy_url=proxy.url,
            config_path=jobs_dir / "mini_config.yaml",
            harbor_dataset=harbor_dataset,
            harbor_agent=harbor_agent,
            agent_config_profile=agent_config_profile,
            n_tasks=n_tasks,
            n_concurrent=n_concurrent,
            n_attempts=n_attempts,
            step_limit=step_limit,
            access_key=access_key,
            task_sandbox_timeout_sec=task_sandbox_timeout_sec,
        )
        job = await Job.create(cfg)
        result = await _run_job_with_proxy_keepalive(
            job,
            proxy,
            timeout_sec=proxy_timeout_sec,
        )
        return extract_scores(result), proxy.url
    finally:
        await e2b_proxy_manager.stop_proxy_sandbox(proxy)


async def _run_job_with_proxy_keepalive(
    job: Any,
    proxy: e2b_proxy_manager.ProxySandbox,
    *,
    timeout_sec: int,
    keepalive_interval_sec: float | None = None,
) -> Any:
    """Run Harbor while refreshing the dedicated proxy sandbox lifetime.

    E2B sandbox timeouts are countdowns. A proxy created with the same timeout
    as a long task can otherwise disappear while Harbor is still executing,
    retrying, verifying, or collecting artifacts. The job and keepalive loop
    are raced so a keepalive failure aborts the job instead of being hidden.
    """
    interval = (
        keepalive_interval_sec
        if keepalive_interval_sec is not None
        else max(10.0, min(300.0, timeout_sec / 3))
    )

    async def _maintain_proxy() -> None:
        while True:
            await asyncio.sleep(interval)
            await e2b_proxy_manager.keepalive(proxy, timeout_sec=timeout_sec)

    job_task = asyncio.create_task(job.run(), name="harbor-job")
    keepalive_task = asyncio.create_task(_maintain_proxy(), name="proxy-keepalive")
    tasks = {job_task, keepalive_task}
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if keepalive_task in done:
            # The loop only terminates by raising; surface that failure and do
            # not let Harbor continue issuing requests to an expiring proxy.
            await keepalive_task
            raise RuntimeError("proxy keepalive loop stopped unexpectedly")
        return await job_task
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
