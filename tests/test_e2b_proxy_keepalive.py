from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend.e2b_eval.e2b_eval import _run_job_with_proxy_keepalive


class _Job:
    def __init__(self, *, delay: float, result: object) -> None:
        self.delay = delay
        self.result = result
        self.cancelled = False

    async def run(self) -> object:
        try:
            await asyncio.sleep(self.delay)
            return self.result
        except asyncio.CancelledError:
            self.cancelled = True
            raise


class E2BProxyKeepaliveTest(unittest.IsolatedAsyncioTestCase):
    async def test_refreshes_proxy_until_job_finishes(self) -> None:
        job = _Job(delay=0.04, result={"ok": True})
        proxy = SimpleNamespace()
        keepalive = AsyncMock()

        with patch(
            "backend.e2b_eval.e2b_eval.e2b_proxy_manager.keepalive",
            keepalive,
        ):
            result = await _run_job_with_proxy_keepalive(
                job,
                proxy,
                timeout_sec=600,
                keepalive_interval_sec=0.01,
            )

        self.assertEqual(result, {"ok": True})
        self.assertGreaterEqual(keepalive.await_count, 1)
        keepalive.assert_awaited_with(proxy, timeout_sec=600)

    async def test_keepalive_failure_cancels_job(self) -> None:
        job = _Job(delay=60, result=None)
        proxy = SimpleNamespace()
        keepalive = AsyncMock(side_effect=RuntimeError("refresh failed"))

        with patch(
            "backend.e2b_eval.e2b_eval.e2b_proxy_manager.keepalive",
            keepalive,
        ):
            with self.assertRaisesRegex(RuntimeError, "refresh failed"):
                await _run_job_with_proxy_keepalive(
                    job,
                    proxy,
                    timeout_sec=600,
                    keepalive_interval_sec=0.01,
                )

        self.assertTrue(job.cancelled)
