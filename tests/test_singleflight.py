"""AI 报告 single-flight：并发合并、取消不污染、错误不共享实例。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="cloud-flight-")
os.environ.setdefault("CLOUD_DATA_DIR", _TMP)
os.environ.setdefault("CLOUD_AI_MODE", "rules")

from tests.support import ensure_pg  # noqa: E402

ensure_pg()

from cloud import api  # noqa: E402


class SingleFlightTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old_submit = api.queue.submit
        with api._flights_lock:
            api._flights.clear()

    async def asyncTearDown(self):
        api.queue.submit = self.old_submit
        with api._flights_lock:
            api._flights.clear()

    async def _wait_started(self, started: threading.Event) -> None:
        for _ in range(2000):
            if started.is_set():
                return
            await asyncio.sleep(0.001)
        self.fail("submit 没有启动")

    async def test_concurrent_same_key_submits_once(self):
        started, release = threading.Event(), threading.Event()
        calls: list[int] = []

        def fake(*args, **kwargs):
            calls.append(1)
            started.set()
            release.wait(5)
            return {"status": "done", "result": {"id": 7}}

        api.queue.submit = fake
        first = asyncio.create_task(
            api._submit_report("fleet", None, "weekly_narrative", "rules", None))
        await self._wait_started(started)
        second = asyncio.create_task(
            api._submit_report("fleet", None, "weekly_narrative", "rules", None))
        await asyncio.sleep(0.05)
        release.set()
        r1, r2 = await asyncio.gather(first, second)
        self.assertEqual(r1, r2)
        self.assertEqual(r1["result"]["id"], 7)
        self.assertEqual(len(calls), 1)

    async def test_owner_cancellation_does_not_cancel_shared_work(self):
        started, release = threading.Event(), threading.Event()
        calls: list[int] = []

        def fake(*args, **kwargs):
            calls.append(1)
            started.set()
            release.wait(5)
            return {"status": "done", "result": {"id": 9}}

        api.queue.submit = fake
        owner = asyncio.create_task(
            api._submit_report("fleet", None, "weekly_narrative", "rules", None))
        await self._wait_started(started)
        follower = asyncio.create_task(
            api._submit_report("fleet", None, "weekly_narrative", "rules", None))
        await asyncio.sleep(0.05)
        owner.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await owner
        release.set()
        result = await asyncio.wait_for(follower, 3)
        self.assertEqual(result["result"]["id"], 9)
        self.assertEqual(len(calls), 1)

    async def test_worker_error_fans_out_fresh_exceptions(self):
        started, release = threading.Event(), threading.Event()
        calls: list[int] = []

        def fake(*args, **kwargs):
            calls.append(1)
            started.set()
            release.wait(5)
            if len(calls) == 1:
                raise ValueError("boom")
            return {"status": "done", "result": {"id": 11}}

        api.queue.submit = fake
        first = asyncio.create_task(
            api._submit_report("fleet", None, "weekly_narrative", "rules", None))
        await self._wait_started(started)
        second = asyncio.create_task(
            api._submit_report("fleet", None, "weekly_narrative", "rules", None))
        await asyncio.sleep(0.05)
        release.set()
        results = await asyncio.gather(first, second, return_exceptions=True)
        self.assertEqual(len(calls), 1)
        for exc in results:
            self.assertIsInstance(exc, ValueError)
            self.assertEqual(str(exc), "boom")
        self.assertIsNot(results[0], results[1], "等待者不能共享同一个异常实例")

        retry = await api._submit_report("fleet", None, "weekly_narrative", "rules", None)
        self.assertEqual(retry["result"]["id"], 11)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
