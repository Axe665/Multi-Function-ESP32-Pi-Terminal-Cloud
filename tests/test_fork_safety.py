"""fork 安全：父进程已打开的连接池/缓存不能被未重置地带进子进程。"""
from __future__ import annotations

import multiprocessing
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="cloud-fork-")
os.environ.setdefault("CLOUD_DATA_DIR", _TMP)
os.environ.setdefault("CLOUD_AI_MODE", "rules")

from tests.support import ensure_pg  # noqa: E402

ensure_pg()

from cloud import auth, queue, store  # noqa: E402


def _child(conn, parent_pid: int) -> None:
    try:
        # 子进程里父进程的池/锁必须已重置
        assert store._pool is None, "store 连接池没有在 fork 后重置"
        assert queue._pools == {}, "Redis 连接池没有在 fork 后重置"
        assert auth._creds_cache is None, "auth 缓存没有在 fork 后重置"
        with store.connect() as db:
            assert db.execute("SELECT 1 AS n").fetchone()["n"] == 1
            assert db.info.backend_pid != parent_pid, "子进程复用了父进程的 PG 连接"
        queue.cache_get("fork-test-missing")
        auth.required()
        conn.send("ok")
    except BaseException as exc:  # noqa: BLE001
        conn.send(f"err:{type(exc).__name__}:{exc}")
        raise
    finally:
        conn.close()


class ForkSafetyTest(unittest.TestCase):
    def test_child_gets_fresh_pools(self):
        store.init_db()
        with store.connect() as db:
            parent_pid = db.info.backend_pid
        # 让父进程先建好 Redis 缓存连接池与 auth 缓存
        queue.cache_get("fork-test-warmup")
        auth.required()
        self.assertIsNotNone(store._pool)
        self.assertTrue(queue._pools)

        ctx = multiprocessing.get_context("fork")
        parent_conn, child_conn = ctx.Pipe(duplex=True)
        proc = ctx.Process(target=_child, args=(child_conn, parent_pid))
        proc.start()
        child_conn.close()
        proc.join(15)
        if proc.is_alive():
            proc.terminate()
            proc.join(5)
            parent_conn.close()
            self.fail("fork 子进程挂起（可能继承了被持有的锁/连接）")
        message = parent_conn.recv() if parent_conn.poll(1) else None
        parent_conn.close()
        self.assertEqual(proc.exitcode, 0, message)
        self.assertEqual(message, "ok")


if __name__ == "__main__":
    unittest.main()
