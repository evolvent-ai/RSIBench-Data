from typing import override

from harbor.agents.installed.mini_swe_agent import MiniSweAgent
from harbor.environments.base import BaseEnvironment


class MiniSweAgentPinned(MiniSweAgent):
    @override
    async def install(self, environment: BaseEnvironment) -> None:
        await self.exec_as_root(
            environment,
            command=(
                "if command -v apt-get &>/dev/null; then"
                "  apt-get update && apt-get install -y curl build-essential git;"
                " elif command -v apk &>/dev/null; then"
                "  apk add --no-cache curl bash build-base git python3 py3-pip;"
                " elif command -v yum &>/dev/null; then"
                "  yum install -y curl git gcc make;"
                " elif command -v dnf &>/dev/null; then"
                "  dnf install -y curl git gcc make;"
                " else"
                '  echo "Warning: No known package manager found, assuming build tools are available" >&2;'
                " fi"
            ),
            env={"DEBIAN_FRONTEND": "noninteractive"},
        )
        version_spec = f"=={self._version}" if self._version else ""
        await self.exec_as_agent(
            environment,
            command=(
                "set -euo pipefail; "
                "if ! command -v uv >/dev/null 2>&1; then"
                "  curl -LsSf https://astral.sh/uv/0.7.13/install.sh | sh;"
                " fi && "
                'if ! grep -q \'export PATH="$HOME/.local/bin:$PATH"\' "$HOME/.bashrc" 2>/dev/null; then'
                '  echo \'export PATH="$HOME/.local/bin:$PATH"\' >> "$HOME/.bashrc";'
                " fi && "
                'if [ -f "$HOME/.local/bin/env" ]; then source "$HOME/.local/bin/env"; fi && '
                'export PATH="$HOME/.local/bin:$PATH" && '
                f"uv tool install mini-swe-agent{version_spec} --with 'litellm==1.91.0' && "
                "mini-swe-agent --help"
            ),
        )
