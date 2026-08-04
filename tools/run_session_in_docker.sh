#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

source "$REPO_ROOT/runner/lib/load_env.sh"
load_rsibench_data_env "$REPO_ROOT/.env" preserve

: "${RSIBENCH_DOCKER_IMAGE:=rsibench-runtime:ubuntu24-claude-2.1.197-codex-0.142.5}"
: "${RSIBENCH_DOCKER_REPO_MOUNT:=/data/RSIBench-Data}"
: "${RSIBENCH_DOCKER_NETWORK:=host}"
: "${RSIBENCH_DOCKER_REMOVE:=1}"
: "${RSIBENCH_DOCKER_HIDE_ARCHIVE:=1}"
: "${RSIBENCH_DOCKER_AUTO_ARCHIVE:=1}"
: "${RSIBENCH_DOCKER_ARCHIVE_DIR:=$REPO_ROOT/archived_artifacts}"
: "${RSIBENCH_DOCKER_ARCHIVE_MOUNT:=$RSIBENCH_DOCKER_REPO_MOUNT/archived_artifacts}"

if [ "${1:-}" = "--help" ]; then
  cat <<EOF_HELP
Usage: bash tools/run_session_in_docker.sh [COMMAND...]

Without COMMAND, run bash runner/run_session.sh inside Docker.
With COMMAND, run that command inside the same Docker runtime.

Common configuration:
  RSIBENCH_DOCKER_IMAGE=$RSIBENCH_DOCKER_IMAGE
  RSIBENCH_DOCKER_NETWORK=$RSIBENCH_DOCKER_NETWORK
  RSIBENCH_DOCKER_REMOVE=$RSIBENCH_DOCKER_REMOVE
  RSIBENCH_DOCKER_HIDE_ARCHIVE=$RSIBENCH_DOCKER_HIDE_ARCHIVE
  RSIBENCH_DOCKER_AUTO_ARCHIVE=$RSIBENCH_DOCKER_AUTO_ARCHIVE
  RSIBENCH_DOCKER_ARCHIVE_DIR=$RSIBENCH_DOCKER_ARCHIVE_DIR

Build default image:
  docker build --network=host \
    --build-arg CLAUDE_CODE_VERSION=2.1.197 \
    --build-arg CODEX_CLI_VERSION=0.142.5 \
    --build-arg HTTP_PROXY=http://127.0.0.1:7890 \
    --build-arg HTTPS_PROXY=http://127.0.0.1:7890 \
    -f docker/rsibench-runtime.Dockerfile \
    -t $RSIBENCH_DOCKER_IMAGE \
    docker
EOF_HELP
  exit 0
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "docker not found. Install Docker or run bash runner/run_session.sh directly." >&2
  exit 1
fi

if [ "$REPO_ROOT" != "$RSIBENCH_DOCKER_REPO_MOUNT" ]; then
  echo "tools/run_session_in_docker.sh expects repo at $RSIBENCH_DOCKER_REPO_MOUNT, got $REPO_ROOT" >&2
  echo "Set RSIBENCH_DOCKER_REPO_MOUNT to use a different same-path mount." >&2
  exit 2
fi

if ! docker image inspect "$RSIBENCH_DOCKER_IMAGE" >/dev/null 2>&1; then
  cat >&2 <<EOF_IMAGE
Docker image not found: $RSIBENCH_DOCKER_IMAGE
Build it with:
  docker build --network=host \
    --build-arg CLAUDE_CODE_VERSION=2.1.197 \
    --build-arg CODEX_CLI_VERSION=0.142.5 \
    --build-arg HTTP_PROXY=http://127.0.0.1:7890 \
    --build-arg HTTPS_PROXY=http://127.0.0.1:7890 \
    -f docker/rsibench-runtime.Dockerfile \
    -t $RSIBENCH_DOCKER_IMAGE \
    docker
EOF_IMAGE
  exit 3
fi

if [ "$#" -gt 0 ]; then
  CONTAINER_COMMAND=("$@")
  DEFAULT_SESSION_COMMAND=0
else
  CONTAINER_COMMAND=(bash runner/run_session.sh)
  DEFAULT_SESSION_COMMAND=1
fi

DOCKER_RM_ARGS=()
if [ "$RSIBENCH_DOCKER_REMOVE" = "1" ]; then
  DOCKER_RM_ARGS=(--rm)
fi

DOCKER_NETWORK_ARGS=()
if [ -n "$RSIBENCH_DOCKER_NETWORK" ]; then
  DOCKER_NETWORK_ARGS=(--network "$RSIBENCH_DOCKER_NETWORK")
fi

ENV_FILE_ARGS=()
if [ -f "$REPO_ROOT/.env" ]; then
  ENV_FILE_ARGS=(--env-file "$REPO_ROOT/.env")
fi

ARCHIVE_MOUNT_ARGS=()
if [ "$RSIBENCH_DOCKER_HIDE_ARCHIVE" = "1" ]; then
  ARCHIVE_MOUNT_ARGS=(--tmpfs "$RSIBENCH_DOCKER_ARCHIVE_MOUNT:rw,nosuid,nodev,noexec,size=64m")
fi

PASSTHROUGH_ENV=(
  RUN_ID
  DATA_AGENT_HARNESS
  DATA_AGENT_MODEL
  TARGET_MODEL
  TARGET_BENCHMARK
  WALL_TIME_BUDGET_SEC
  TINKER_COST_BUDGET_USD
  RUN_OFFICIAL_EVAL
  DATA_AGENT_REPROMPT
  MIN_REMAINING_SEC
  TAMPER_AUDIT_ENFORCE
  HARBOR_DATASET
  HARBOR_AGENT
  HARBOR_AGENT_CONFIG_PROFILE
  OFFICIAL_EVAL_N_TASKS
  OFFICIAL_EVAL_N_CONCURRENT
  OFFICIAL_EVAL_STEP_LIMIT
  OFFICIAL_EVAL_N_ATTEMPTS
  PYTHON_BIN
  CLAUDE_PERMISSION_MODE
  CLAUDE_SKIP_PERMISSIONS
  CLAUDE_ALLOWED_TOOLS
  CLAUDE_CODE_ARGS
  BASH_MAX_TIMEOUT_MS
)

DOCKER_ENV_ARGS=(
  -e "PATH=/data/RSIBench-Data/.venv/bin:/root/.local/bin:/usr/local/bin:/usr/bin:/bin"
)
for key in "${PASSTHROUGH_ENV[@]}"; do
  if [ -v "$key" ]; then
    DOCKER_ENV_ARGS+=(--env "$key=${!key}")
  fi
done

set +e
docker run \
  "${DOCKER_RM_ARGS[@]}" \
  "${DOCKER_NETWORK_ARGS[@]}" \
  -v "$REPO_ROOT:$RSIBENCH_DOCKER_REPO_MOUNT" \
  "${ARCHIVE_MOUNT_ARGS[@]}" \
  -w "$RSIBENCH_DOCKER_REPO_MOUNT" \
  "${ENV_FILE_ARGS[@]}" \
  "${DOCKER_ENV_ARGS[@]}" \
  "$RSIBENCH_DOCKER_IMAGE" \
  "${CONTAINER_COMMAND[@]}"
DOCKER_RC="$?"
set -e

if [ "$DEFAULT_SESSION_COMMAND" = "1" ] && [ "$RSIBENCH_DOCKER_AUTO_ARCHIVE" = "1" ] && [ -n "${RUN_ID:-}" ]; then
  ARCHIVE_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
  ARCHIVE_TARGET="$RSIBENCH_DOCKER_ARCHIVE_DIR/${RUN_ID}__${ARCHIVE_STAMP}__rc${DOCKER_RC}"
  mkdir -p "$ARCHIVE_TARGET/runs"
  shopt -s nullglob
  ARCHIVED_ANY=0
  for path in "$REPO_ROOT/artifacts/runs/$RUN_ID" "$REPO_ROOT/artifacts/runs/$RUN_ID"-*; do
    if [ -e "$path" ]; then
      mv "$path" "$ARCHIVE_TARGET/runs/$(basename "$path")"
      ARCHIVED_ANY=1
    fi
  done
  shopt -u nullglob
  if [ "$ARCHIVED_ANY" = "1" ]; then
    cat > "$ARCHIVE_TARGET/archive_metadata.json" <<EOF_ARCHIVE
{
  "run_id": "$RUN_ID",
  "docker_rc": $DOCKER_RC,
  "archived_at_utc": "$ARCHIVE_STAMP",
  "source_runs_root": "$REPO_ROOT/artifacts/runs",
  "archive_target": "$ARCHIVE_TARGET"
}
EOF_ARCHIVE
    echo "Archived Docker run artifacts to $ARCHIVE_TARGET" >&2
  else
    rmdir "$ARCHIVE_TARGET/runs" "$ARCHIVE_TARGET" 2>/dev/null || true
    echo "No artifacts found to archive for RUN_ID=$RUN_ID" >&2
  fi
fi

exit "$DOCKER_RC"
