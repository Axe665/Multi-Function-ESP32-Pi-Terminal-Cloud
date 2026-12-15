"""连接池复用/事务语义与摄取批量写入 + 原子计数/审计。"""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path

import psycopg.conninfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="cloud-pool-")
os.environ.setdefault("CLOUD_DATA_DIR", _TMP)
os.environ.setdefault("CLOUD_AI_MODE", "rules")

from tests.support import ensure_pg  # noqa: E402

ensure_pg()

from cloud import config, store  # noqa: E402


class PoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init_db()

    def test_pool_is_reused_for_same_dsn(self):
        self.assertIs(store._get_pool(), store._get_pool())
        with store.connect() as conn:
            first_pid = conn.info.backend_pid
        with store.connect() as conn:
            second_pid = conn.info.backend_pid
        self.assertEqual(first_pid, second_pid)

    def test_dsn_change_rebuilds_pool(self):
        old_dsn = config.PG_DSN
        first = store._get_pool()
        config.PG_DSN = psycopg.conninfo.make_conninfo(old_dsn, application_name="pool-test")
        try:
            second = store._get_pool()
            self.assertIsNot(first, second)
            with store.connect() as conn:
                self.assertEqual(conn.execute("SELECT 1 AS n").fetchone()["n"], 1)
        finally:
            config.PG_DSN = old_dsn
        self.assertIsNot(store._get_pool(), second)

    def test_rollback_on_exception_and_commit_on_normal_exit(self):
        edge_id = "edge-pool-tx"
        with store.connect() as conn:
            conn.execute("DELETE FROM edges WHERE edge_id=%s", (edge_id,))
        with self.assertRaises(RuntimeError):
            with store.connect() as conn:
                conn.execute("INSERT INTO edges(edge_id, name, last_seen) VALUES(%s,%s,%s)",
                             (edge_id, "回滚", 0))
                raise RuntimeError("boom")
        with store.connect() as conn:
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM edges WHERE edge_id=%s", (edge_id,)).fetchone())
        with store.connect() as conn:
            conn.execute("INSERT INTO edges(edge_id, name, last_seen) VALUES(%s,%s,%s)",
                         (edge_id, "提交", 0))
        with store.connect() as conn:
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM edges WHERE edge_id=%s", (edge_id,)).fetchone())
            conn.execute("DELETE FROM edges WHERE edge_id=%s", (edge_id,))


class IngestBatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init_db()
        with store.connect() as conn:
            conn.execute("DELETE FROM devices WHERE edge_id=%s", ("edge-batch",))
            conn.execute("DELETE FROM edges WHERE edge_id=%s", ("edge-batch",))
            conn.execute("DELETE FROM reports WHERE edge_id=%s", ("edge-batch",))
            conn.execute("DELETE FROM advice WHERE edge_id=%s", ("edge-batch",))
            conn.execute("DELETE FROM telemetry_daily WHERE edge_id=%s", ("edge-batch",))

    def _payload(self, report_id: str) -> dict:
        day = dt.date.today().isoformat()
        return {
            "edge_id": "edge-batch", "report_id": report_id, "edge_name": "批量",
            "edge_version": "1.0.0",
            "privacy": {"group_analysis": True},
            "devices": [{"device_id": "dev-batch", "scene": "test",
                         "modules": ["m"], "last_seen": None}],
            "telemetry_daily": [
                {"device_id": "dev-batch", "day": day, "metric": f"m{i}",
                 "n_subjects": 6, "n_samples": 60, "mean": 1.0, "slope": 0.0,
                 "z": 0.1, "k": 6}
                for i in range(1200)
            ],
            "advice": [{"device_id": "dev-batch", "text": "批量建议", "risk": "watch",
                        "confidence": 0.5, "source": "local",
                        "created_at": store.now_ms()}],
            "word_freq": [{"day": day, "word": "批量", "count": 1}],
        }

    def test_batch_write_and_atomic_counters_audit(self):
        with store.connect() as conn:
            before = {r["key"]: r["value"] for r in conn.execute(
                "SELECT key, value FROM counters")}
            audit_before = conn.execute(
                "SELECT COUNT(*) AS n FROM audit WHERE action='ingest.accept'"
                " AND target='edge-batch'").fetchone()["n"]

        payload = self._payload("batch-0001")
        result = store.ingest_report(
            payload,
            counters={"rows_ingested": 1200, "reported_suppressed": 3},
            audit_entry=("edge", "ingest.accept", "edge-batch",
                         {"report_id": "batch-0001", "rows": 1200}),
        )
        self.assertEqual(result, {"duplicate": False, "rows": 1200})
        with store.connect() as conn:
            n = conn.execute("SELECT COUNT(*) AS n FROM telemetry_daily"
                             " WHERE edge_id='edge-batch'").fetchone()["n"]
            after = {r["key"]: r["value"] for r in conn.execute(
                "SELECT key, value FROM counters")}
            audit_after = conn.execute(
                "SELECT COUNT(*) AS n FROM audit WHERE action='ingest.accept'"
                " AND target='edge-batch'").fetchone()["n"]
        self.assertEqual(n, 1200)
        self.assertEqual(after.get("rows_ingested", 0) - before.get("rows_ingested", 0), 1200)
        self.assertEqual(after.get("reported_suppressed", 0)
                         - before.get("reported_suppressed", 0), 3)
        self.assertEqual(audit_after - audit_before, 1)

        dup = store.ingest_report(
            payload,
            counters={"rows_ingested": 1200, "reported_suppressed": 3},
            audit_entry=("edge", "ingest.accept", "edge-batch",
                         {"report_id": "batch-0001", "rows": 1200}),
        )
        self.assertEqual(dup, {"duplicate": True, "rows": 0})
        with store.connect() as conn:
            after_dup = {r["key"]: r["value"] for r in conn.execute(
                "SELECT key, value FROM counters")}
            audit_dup = conn.execute(
                "SELECT COUNT(*) AS n FROM audit WHERE action='ingest.accept'"
                " AND target='edge-batch'").fetchone()["n"]
        self.assertEqual(after_dup.get("rows_ingested", 0), after.get("rows_ingested", 0))
        self.assertEqual(audit_dup, audit_after)


if __name__ == "__main__":
    unittest.main()
