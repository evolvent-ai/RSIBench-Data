"""Harbor E2B environment with a configurable sandbox lifetime.

Harbor 0.17.1 requests a 24-hour E2B sandbox unconditionally. E2B Hobby rejects
that request before a task starts because the plan caps sandbox lifetime at one
hour. This subclass changes only the requested lifetime for functional smoke
tests; task images, agents, network policy, execution, and verification remain
Harbor-controlled.
"""

from e2b import AsyncSandbox
from harbor.environments.e2b import E2BEnvironment
from harbor.models.task.config import NetworkMode


class HobbyE2BEnvironment(E2BEnvironment):
    def __init__(self, *args, sandbox_timeout_sec: int = 3500, **kwargs):
        super().__init__(*args, **kwargs)
        if not 1 <= sandbox_timeout_sec <= 3600:
            raise ValueError("sandbox_timeout_sec must be between 1 and 3600")
        self._sandbox_timeout_sec = sandbox_timeout_sec

    async def _create_sandbox(self):
        metadata = {
            "environment_name": self.environment_name,
            "session_id": self.session_id,
            "rsibench_mode": "hobby-smoke-test",
        }
        self._sandbox = await AsyncSandbox.create(
            template=self._template_name,
            metadata=metadata,
            timeout=self._sandbox_timeout_sec,
            allow_internet_access=(
                self.network_policy.network_mode != NetworkMode.NO_NETWORK
            ),
            network=self._sandbox_create_network_options(),
        )
