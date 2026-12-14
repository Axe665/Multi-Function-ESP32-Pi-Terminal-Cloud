"""云存储层：主库 Postgres 16，DDL 与架构文档 §6.2 一致。

只存日聚合、建议文本与 AI 报告，不存逐条原始记录。
库里的时间列按文档用 DATE / TIMESTAMPTZ，但对外的 JSON 仍是毫秒整数，
前端不用为换库改一行。
"""
from __future__ import annotations

import atexit
import datetime as dt
import json
import os
import threading
import time
from decimal import Decimal
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS edges (
  edge_id   TEXT PRIMARY KEY,
  name      TEXT,
  cert_fp   TEXT,
  last_seen BIGINT,      -- 毫秒时间戳，INTEGER 装不下（文档写的是 INTEGER，这里是必要的修正）
  version   TEXT,
  group_analysis BOOLEAN NOT NULL DEFAULT FALSE,   -- 文档 §8.3：默认关
  is_demo   BOOLEAN NOT NULL DEFAULT FALSE
);
-- 老库补列：群体分析开关随 edge-report 一起上报（文档 §8.5）
ALTER TABLE edges ADD COLUMN IF NOT EXISTS group_analysis BOOLEAN NOT NULL DEFAULT FALSE;
-- 老库改成默认关：以前建的表默认 TRUE，等于没同意也参与群体分析
ALTER TABLE edges ALTER COLUMN group_analysis SET DEFAULT FALSE;
-- 演示边单独标记：心跳只补给它们，别把真实边的 last_seen 一起刷新
ALTER TABLE edges ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS devices (
  device_id    TEXT PRIMARY KEY,
  edge_id      TEXT NOT NULL REFERENCES edges(edge_id),
  scene        TEXT,
  modules_json TEXT,
  last_seen    BIGINT
);

CREATE TABLE IF NOT EXISTS telemetry_daily (
  edge_id     TEXT,
  device_id   TEXT,
  day         DATE,
  metric      TEXT,
  n_subjects  INTEGER,
  n_samples   INTEGER,
  mean        DOUBLE PRECISION,
  slope       DOUBLE PRECISION,
  z           DOUBLE PRECISION,
  k           INTEGER,
  module_id   INTEGER DEFAULT 0,
  label       TEXT,
  unit        TEXT,
  table_name  TEXT,
  PRIMARY KEY (edge_id, device_id, day, metric)
);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_daily_metric ON telemetry_daily(metric, day);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_daily_edge ON telemetry_daily(edge_id, day);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_daily_day ON telemetry_daily(day);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_daily_day_edge ON telemetry_daily(day, edge_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_daily_edge_device_metric_day
  ON telemetry_daily(edge_id, device_id, metric, day);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_devices_edge ON devices(edge_id);

CREATE TABLE IF NOT EXISTS advice (
  id         BIGSERIAL PRIMARY KEY,
  edge_id    TEXT,
  device_id  TEXT,
  text       TEXT,
  risk       TEXT,
  confidence DOUBLE PRECISION,
  source     TEXT,
  created_at TIMESTAMPTZ NOT NULL,
  UNIQUE(edge_id, device_id, created_at, text)
);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_advice_edge_created ON advice(edge_id, created_at);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_advice_created ON advice(created_at);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_advice_risk_created ON advice(risk, created_at);

CREATE TABLE IF NOT EXISTS ai_reports (
  id           BIGSERIAL PRIMARY KEY,
  scope        TEXT,
  scope_id     TEXT,
  period_start DATE,
  period_end   DATE,
  model        TEXT,
  prompt_hash  TEXT,
  content      TEXT,
  tokens_in    INTEGER DEFAULT 0,
  tokens_out   INTEGER DEFAULT 0,
  status       TEXT NOT NULL DEFAULT 'ok',   -- ok=模型生成 / fallback=规则兜底（文档 §6.4）
  created_at   TIMESTAMPTZ NOT NULL
);
-- 老库补列：报告生成状态（文档 §6.4）
ALTER TABLE ai_reports ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'ok';
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ai_reports_scope_period
  ON ai_reports(scope, scope_id, period_end, created_at);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ai_reports_created ON ai_reports(created_at);

CREATE TABLE IF NOT EXISTS word_freq (
  day   DATE,
  scope TEXT,
  word  TEXT,
  count INTEGER,
  PRIMARY KEY (day, scope, word)
);

CREATE TABLE IF NOT EXISTS audit (
  id         BIGSERIAL PRIMARY KEY,
  actor      TEXT,
  action     TEXT,
  target     TEXT,
  detail     JSONB,
  created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_audit_action_created ON audit(action, created_at);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_audit_created ON audit(created_at);

CREATE TABLE IF NOT EXISTS alert_state (
  alert_key   TEXT PRIMARY KEY,
  acked_at    TIMESTAMPTZ,
  acked_by    TEXT,
  muted_until TIMESTAMPTZ,
  mute_reason TEXT,
  updated_at  TIMESTAMPTZ NOT NULL
);

-- 文档之外的两张辅助表：幂等收件箱与计数器
CREATE TABLE IF NOT EXISTS reports (
  edge_id     TEXT NOT NULL,
  report_id   TEXT NOT NULL,
  received_at TIMESTAMPTZ NOT NULL,
  raw_bytes   INTEGER NOT NULL,
  PRIMARY KEY (edge_id, report_id)
);
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_reports_received ON reports(received_at);

CREATE TABLE IF NOT EXISTS counters (
  key   TEXT PRIMARY KEY,
  value BIGINT NOT NULL
);

-- 管理员凭据（设置页写入）：单行；password_hash 为 NULL 表示「显式关闭登录」，
-- 与「没有这一行」不同——后者才回落到环境变量。
CREATE TABLE IF NOT EXISTS auth_config (
  id            SMALLINT PRIMARY KEY CHECK (id = 1),
  password_hash TEXT,
  totp_secret   TEXT,
  updated_at    BIGINT NOT NULL
);

-- 一次性数据回填的标记：老库升级后只跑一次全表 UPDATE
CREATE TABLE IF NOT EXISTS schema_meta (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def now_ms() -> int:
    return int(time.time() * 1000)


def _ms(when: Any) -> Any:
    """ms 整数 → TIMESTAMPTZ 参数。"""
    return dt.datetime.fromtimestamp(when / 1000.0, tz=dt.timezone.utc)


def _plain(value: Any) -> Any:
    """把库里的 date/datetime/Decimal 还原成 JSON 友好的类型。"""
    if isinstance(value, dt.datetime):
        return int(value.timestamp() * 1000)
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (dt.timedelta,)):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    return value


def _row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: _plain(v) for k, v in row.items()}


_pool_lock = threading.Lock()
_pool: Any = None
_pool_dsn: str | None = None
_fork_orphans: list[Any] = []


def _close_pool() -> None:
    global _pool, _pool_dsn
    with _pool_lock:
        pool, _pool, _pool_dsn = _pool, None, None
    if pool is not None:
        try:
            pool.close()
        except Exception:  # noqa: BLE001 —— 退出路径上不抛
            pass


atexit.register(_close_pool)


def _after_fork_child() -> None:
    """fork 后子进程不能碰父进程的池/锁/连接；旧对象只留着不主动关闭。"""
    global _pool_lock, _pool, _pool_dsn
    if _pool is not None:
        _fork_orphans.append(_pool)
    _pool = None
    _pool_dsn = None
    _pool_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_child)


def _get_pool() -> Any:
    """按当前 DSN 懒建连接池；测试或运行时改了 config.PG_DSN 就换新池。"""
    global _pool, _pool_dsn
    dsn = config.PG_DSN
    with _pool_lock:
        if _pool is not None and _pool_dsn == dsn:
            return _pool
        old = _pool
        _pool = None
        if old is not None:
            try:
                old.close()
            except Exception:  # noqa: BLE001
                pass
        from psycopg_pool import ConnectionPool
        options = "-c idle_in_transaction_session_timeout=60000"
        if config.DB_STATEMENT_TIMEOUT_MS > 0:
            options = f"-c statement_timeout={config.DB_STATEMENT_TIMEOUT_MS} " + options
        pool = ConnectionPool(
            conninfo=dsn,
            min_size=config.DB_POOL_MIN,
            max_size=config.DB_POOL_MAX,
            timeout=config.DB_POOL_TIMEOUT,
            kwargs={"row_factory": dict_row, "connect_timeout": 5, "options": options},
            check=ConnectionPool.check_connection,
            open=True,
        )
        _pool = pool
        _pool_dsn = dsn
        return pool


@contextmanager
def connect():
    """一次事务。调用方不 commit，退出时统一提交，异常回滚。"""
    with _get_pool().connection() as conn:
        yield conn


_INIT_LOCK_ID = 20261109


def init_db() -> None:
    """建表/迁移。自动提交连接：允许并发建索引，且不受语句超时限制。"""
    dsn = config.PG_DSN
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row,
                         connect_timeout=5) as conn:
        # 会话级设置：迁移/大表建索引不因为 60s 语句超时半路失败
        conn.execute("SET statement_timeout = 0")
        conn.execute("SET idle_in_transaction_session_timeout = 0")
        conn.execute("SELECT pg_advisory_lock(%s)", (_INIT_LOCK_ID,))
        try:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)
            # 老库修正：毫秒时间戳必须能放进列里
            for table in ("edges", "devices"):
                row = conn.execute(
                    "SELECT data_type FROM information_schema.columns"
                    " WHERE table_name=%s AND column_name='last_seen'", (table,)).fetchone()
                if row and row["data_type"] == "integer":
                    conn.execute(f"ALTER TABLE {table} ALTER COLUMN last_seen TYPE BIGINT")
            # 规则模板生成的旧记录补成 fallback：用 schema_meta 标记只跑一次
            marker = conn.execute(
                "SELECT 1 FROM schema_meta WHERE key='ai_reports_fallback_v1'").fetchone()
            if not marker:
                conn.execute(
                    "UPDATE ai_reports SET status='fallback'"
                    " WHERE model='rules-v1' AND status='ok'")
                conn.execute(
                    "INSERT INTO schema_meta(key, value) VALUES('ai_reports_fallback_v1','1')"
                    " ON CONFLICT(key) DO NOTHING")
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_INIT_LOCK_ID,))


def _bump(conn: Any, key: str, n: int = 1) -> None:
    conn.execute(
        "INSERT INTO counters(key, value) VALUES(%s,%s) "
        "ON CONFLICT(key) DO UPDATE SET value = counters.value + EXCLUDED.value", (key, n))


def bump(key: str, n: int = 1) -> None:
    with connect() as conn:
        _bump(conn, key, n)


def set_counter(key: str, value: int) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO counters(key, value) VALUES(%s,%s) "
            "ON CONFLICT(key) DO UPDATE SET value = EXCLUDED.value", (key, int(value)))


def claim_totp_step(step: int) -> bool:
    """原子地占掉一个 TOTP 时间步：只有比已记录的步号大才成功。"""
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO counters(key, value) VALUES('admin_totp_step', %s) "
            "ON CONFLICT(key) DO UPDATE SET value = EXCLUDED.value "
            "WHERE counters.value < EXCLUDED.value", (int(step),))
        return cur.rowcount > 0


def counters() -> dict[str, int]:
    with connect() as conn:
        return {r["key"]: r["value"] for r in conn.execute("SELECT * FROM counters")}


def get_auth_config() -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT password_hash, totp_secret FROM auth_config WHERE id = 1").fetchone()
    return dict(row) if row else None


def set_auth_config(password_hash: str | None, totp_secret: str | None,
                    reset_totp_step: bool = False) -> None:
    """写入单行凭据；两个都传 None 就是「保持开放」的墓碑行。

    reset_totp_step 为真时在同一事务里把防重放步号清零。
    """
    with connect() as conn:
        conn.execute(
            "INSERT INTO auth_config(id, password_hash, totp_secret, updated_at) "
            "VALUES(1,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET "
            "password_hash=EXCLUDED.password_hash, totp_secret=EXCLUDED.totp_secret, "
            "updated_at=EXCLUDED.updated_at",
            (password_hash, totp_secret, now_ms()))
        if reset_totp_step:
            conn.execute(
                "INSERT INTO counters(key, value) VALUES('admin_totp_step', 0) "
                "ON CONFLICT(key) DO UPDATE SET value = 0")


def _audit(conn: Any, actor: str, action: str, target: str,
           detail: dict[str, Any] | None = None) -> None:
    conn.execute(
        "INSERT INTO audit(actor, action, target, detail, created_at) VALUES(%s,%s,%s,%s,%s)",
        (actor, action, target, json.dumps(detail or {}, ensure_ascii=False, default=str),
         _ms(now_ms())))


def audit(actor: str, action: str, target: str, detail: dict[str, Any] | None = None) -> None:
    with connect() as conn:
        _audit(conn, actor, action, target, detail)


def audit_since(action: str, since_ms: int) -> bool:
    """since_ms 之后有没有这条审计。排期用它判断「今天做过了没」。"""
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM audit WHERE action=%s AND created_at >= %s LIMIT 1",
            (action, _ms(since_ms))).fetchone()
    return row is not None


def table_counts(tables: tuple[str, ...] = ("edges", "devices", "telemetry_daily", "advice")) -> dict[str, int]:
    with connect() as conn:
        return {t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in tables}


_INGEST_BATCH = 1000


def _batched(conn: Any, sql: str, params: list[tuple[Any, ...]]) -> None:
    """按批 executemany：psycopg 用 pipeline 发，5000 行不再是一次一行往返。"""
    with conn.cursor() as cur:
        for i in range(0, len(params), _INGEST_BATCH):
            cur.executemany(sql, params[i:i + _INGEST_BATCH])


def ingest_report(payload: dict[str, Any], counters: dict[str, int] | None = None,
                  audit_entry: tuple[str, str, str, dict[str, Any]] | None = None,
                  audits: list[tuple[str, str, str, dict[str, Any]]] | None = None
                  ) -> dict[str, Any]:
    """幂等写入一份 edge-report。返回 {duplicate, rows}。

    counters / audit_entry / audits 只在非重复上报时、与主体写入同一事务里落库。
    """
    edge_id = payload["edge_id"]
    report_id = payload["report_id"]
    now = now_ms()
    new_ga = bool(payload["privacy"].get("group_analysis", False))
    visibility_changed = False
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO reports(edge_id, report_id, received_at, raw_bytes) VALUES(%s,%s,%s,%s)"
            " ON CONFLICT DO NOTHING",
            (edge_id, report_id, _ms(now), len(json.dumps(payload))))
        if cur.rowcount == 0:
            return {"duplicate": True, "rows": 0}
        old = conn.execute(
            "SELECT group_analysis FROM edges WHERE edge_id=%s", (edge_id,)).fetchone()
        old_ga = bool(old["group_analysis"]) if old else False
        visibility_changed = old_ga != new_ga
        conn.execute(
            """INSERT INTO edges(edge_id, name, last_seen, version, group_analysis)
               VALUES(%s,%s,%s,%s,%s)
               ON CONFLICT(edge_id) DO UPDATE SET
                 name=EXCLUDED.name, last_seen=EXCLUDED.last_seen,
                 version=COALESCE(NULLIF(EXCLUDED.version,'unknown'), edges.version),
                 group_analysis=EXCLUDED.group_analysis""",
            (edge_id, payload.get("edge_name") or edge_id, now,
             payload.get("edge_version") or "unknown", new_ga))
        if payload["devices"]:
            _batched(conn,
                """INSERT INTO devices(device_id, edge_id, scene, modules_json, last_seen)
                   VALUES(%s,%s,%s,%s,%s)
                   ON CONFLICT(device_id) DO UPDATE SET
                     edge_id=EXCLUDED.edge_id, scene=EXCLUDED.scene,
                     modules_json=EXCLUDED.modules_json, last_seen=EXCLUDED.last_seen""",
                [(d["device_id"], edge_id, d["scene"], json.dumps(d["modules"]),
                  d.get("last_seen") or now) for d in payload["devices"]])
        if payload["telemetry_daily"]:
            _batched(conn,
                """INSERT INTO telemetry_daily
                   (edge_id, device_id, day, metric, n_subjects, n_samples, mean, slope, z, k,
                    module_id, label, unit, table_name)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT(edge_id, device_id, day, metric) DO UPDATE SET
                     n_subjects=EXCLUDED.n_subjects, n_samples=EXCLUDED.n_samples,
                     mean=EXCLUDED.mean, slope=EXCLUDED.slope, z=EXCLUDED.z, k=EXCLUDED.k,
                     module_id=EXCLUDED.module_id,
                     label=COALESCE(NULLIF(EXCLUDED.label,''), telemetry_daily.label),
                     unit=COALESCE(NULLIF(EXCLUDED.unit,''), telemetry_daily.unit),
                     table_name=COALESCE(NULLIF(EXCLUDED.table_name,''),
                                        telemetry_daily.table_name)""",
                [(edge_id, row["device_id"], row["day"], row["metric"], row["n_subjects"],
                  row["n_samples"], row["mean"], row["slope"], row["z"], row["k"],
                  row.get("module_id", 0), row.get("label", ""), row.get("unit", ""),
                  row.get("table", "samples")) for row in payload["telemetry_daily"]])
        if payload["advice"]:
            _batched(conn,
                """INSERT INTO advice
                   (edge_id, device_id, text, risk, confidence, source, created_at)
                   VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                [(edge_id, a["device_id"], a["text"], a["risk"], a["confidence"],
                  a["source"], _ms(a["created_at"])) for a in payload["advice"]])
        if payload["word_freq"]:
            _batched(conn,
                """INSERT INTO word_freq(day, scope, word, count) VALUES(%s,%s,%s,%s)
                   ON CONFLICT(day, scope, word) DO UPDATE SET count=EXCLUDED.count""",
                [(w["day"], edge_id, w["word"], w["count"]) for w in payload["word_freq"]])
        for key, value in (counters or {}).items():
            _bump(conn, key, value)
        if audit_entry:
            _audit(conn, *audit_entry)
        for entry in audits or []:
            _audit(conn, *entry)
        result = {"duplicate": False, "rows": len(payload["telemetry_daily"])}
    if visibility_changed:
        # 群体分析开关变了，聚合/词云缓存必须立刻失效，不能等 TTL
        from . import queue
        queue.cache_delete_prefix("rollup:")
        queue.cache_delete_prefix("words:")
    return result


# ---------------------------------------------------------------- 查询

def edges() -> list[dict[str, Any]]:
    cutoff = now_ms() - 2 * 3600_000
    with connect() as conn:
        rows = conn.execute(
            """SELECT e.*,
                      (SELECT COUNT(*) FROM devices d WHERE d.edge_id=e.edge_id) AS devices,
                      (SELECT COUNT(*) FROM devices d
                        WHERE d.edge_id=e.edge_id AND d.last_seen>=%s) AS online_devices
               FROM edges e ORDER BY e.edge_id""", (cutoff,)).fetchall()
    return [_row(r) for r in rows]


def devices(edge_id: str | None = None) -> list[dict[str, Any]]:
    """online 由 last_seen 现算，库里不再存这一列；带上是哪条边的开关状态。"""
    sql = ("SELECT d.*, e.group_analysis FROM devices d"
           " JOIN edges e ON e.edge_id=d.edge_id")
    args: tuple = ()
    if edge_id:
        sql += " WHERE d.edge_id=%s"
        args = (edge_id,)
    sql += " ORDER BY d.edge_id, d.device_id"
    cutoff = now_ms() - 2 * 3600_000
    with connect() as conn:
        rows = [_row(r) for r in conn.execute(sql, args)]
    for r in rows:
        r["online"] = bool(r["last_seen"]) and r["last_seen"] >= cutoff
    return rows


# 文档 §8.5：群体分析关掉的边只留在线/健康计数，分析数据一律不参与查询。
VISIBLE_EDGES = "edge_id IN (SELECT edge_id FROM edges WHERE group_analysis)"


def _bucketed(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, list] = {}
    for r in rows:
        buckets.setdefault(r["day"], []).append(r)
    return [{"day": d, "mean": sum(x["mean"] for x in xs) / len(xs),
             "z": sum(x["z"] for x in xs) / len(xs),
             "k": min(x["k"] for x in xs), "n": len(xs)}
            for d, xs in sorted(buckets.items())]


def series(edge_id: str | None, device_id: str | None, metric: str) -> list[dict[str, Any]]:
    sql = f"SELECT day, device_id, edge_id, mean, z, k FROM telemetry_daily WHERE metric=%s AND {VISIBLE_EDGES}"
    args: list[Any] = [metric]
    if edge_id:
        sql += " AND edge_id=%s"; args.append(edge_id)
    if device_id:
        sql += " AND device_id=%s"; args.append(device_id)
    sql += " ORDER BY day"
    with connect() as conn:
        rows = [_row(r) for r in conn.execute(sql, args)]
    return _bucketed(rows)


def series_grouped(metric: str, by: str = "edge") -> dict[tuple, list[dict[str, Any]]]:
    """一条查询拿全部边/设备的序列，供 /compare 避免逐边逐设备往返。"""
    cols = "edge_id" if by == "edge" else "edge_id, device_id"
    sql = (f"SELECT {cols}, day, mean, z, k FROM telemetry_daily"
           f" WHERE metric=%s AND {VISIBLE_EDGES} ORDER BY day")
    with connect() as conn:
        rows = [_row(r) for r in conn.execute(sql, (metric,))]
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for r in rows:
        key = (r["edge_id"],) if by == "edge" else (r["edge_id"], r["device_id"])
        groups.setdefault(key, []).append(r)
    return {k: _bucketed(v) for k, v in groups.items()}


def heatmap(edge_id: str, device_id: str, metric: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT day, mean, z FROM telemetry_daily"
            f" WHERE edge_id=%s AND device_id=%s AND metric=%s AND {VISIBLE_EDGES}",
            (edge_id, device_id, metric)).fetchall()
    return [{"day": r["day"].isoformat() if isinstance(r["day"], dt.date) else r["day"],
             "mean": r["mean"], "z": r["z"]} for r in rows]


def metric_labels() -> list[dict[str, Any]]:
    """云收到过哪些指标 —— 前端下拉框与 AI 的措辞都从这里来。"""
    with connect() as conn:
        rows = conn.execute(
            f"""SELECT metric,
                      MAX(COALESCE(NULLIF(label,''), metric)) AS label,
                      MAX(COALESCE(unit,'')) AS unit,
                      MIN(COALESCE(module_id,0)) AS module_id,
                      COUNT(DISTINCT device_id) AS devices,
                      COUNT(*) AS rows
               FROM telemetry_daily WHERE {VISIBLE_EDGES} GROUP BY metric ORDER BY metric""").fetchall()
    return [_row(r) for r in rows]


def daily_counts(days: int = 7, edge_id: str | None = None) -> list[dict[str, Any]]:
    """按天 × 边的行数，给总览的堆叠柱用；不拉明细。"""
    since = (dt.date.today() - dt.timedelta(days=max(1, days) - 1)).isoformat()
    sql = (f"SELECT day, edge_id, COUNT(*) AS n FROM telemetry_daily "
           f"WHERE day >= %s AND {VISIBLE_EDGES}")
    args: list[Any] = [since]
    if edge_id:
        sql += " AND edge_id=%s"
        args.append(edge_id)
    sql += " GROUP BY day, edge_id ORDER BY day, edge_id"
    with connect() as conn:
        return [_row(r) for r in conn.execute(sql, args)]


def daily_rows(limit: int = 200, edge_id: str | None = None) -> list[dict[str, Any]]:
    sql = f"SELECT * FROM telemetry_daily WHERE {VISIBLE_EDGES}"
    args: list[Any] = []
    if edge_id:
        sql += " AND edge_id=%s"
        args.append(edge_id)
    sql += " ORDER BY day DESC, device_id, metric LIMIT %s"
    args.append(limit)
    with connect() as conn:
        return [_row(r) for r in conn.execute(sql, args)]


def advice(edge_id: str | None = None, risk: str | None = None,
           limit: int = 50) -> list[dict[str, Any]]:
    sql = f"SELECT * FROM advice WHERE {VISIBLE_EDGES}"
    args: list[Any] = []
    if edge_id:
        sql += " AND edge_id=%s"; args.append(edge_id)
    if risk:
        sql += " AND risk=%s"; args.append(risk)
    sql += " ORDER BY created_at DESC LIMIT %s"
    args.append(limit)
    with connect() as conn:
        return [_row(r) for r in conn.execute(sql, args)]


# ---------------------------------------------------------------- 告警

ANOMALY_Z = 2.0
SEVERE_Z = 2.5
DAY_MS = 86_400_000


def _day_no(day: Any) -> int:
    """_plain 把 date 还原成 ISO 字符串，这里两种都接。"""
    if isinstance(day, str):
        day = dt.date.fromisoformat(day[:10])
    return (day - dt.date(1970, 1, 1)).days


def _states() -> dict[str, dict[str, Any]]:
    with connect() as conn:
        return {r["alert_key"]: _row(r) for r in conn.execute("SELECT * FROM alert_state")}


def alert_feed(days: int = 30, stale_ms: int = 2 * 3600_000,
               at: int | None = None,
               edges_rows: list[dict[str, Any]] | None = None,
               devices_rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """云端告警走日聚合的 z：一条 = 一段连续越界的日子。

    与边仓同一套判定（单日 |z|≥2 注意，连续两日 |z|≥2.5 严重），
    只是窗口从 5 分钟换成 1 天。已恢复由后续正常日推出，不落库。
    edges_rows/devices_rows 可由调用方传入已查好的结果，避免重复扫描。
    """
    now = at if at is not None else now_ms()
    since = (dt.date.today() - dt.timedelta(days=max(1, days))).isoformat()
    with connect() as conn:
        rows = [_row(r) for r in conn.execute(
            f"""SELECT * FROM telemetry_daily WHERE day>=%s AND {VISIBLE_EDGES}
               ORDER BY device_id, metric, day""", (since,))]

    runs: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for r in rows:
        key = (r["device_id"], r["metric"])
        z = abs(r["z"] or 0)
        if z < ANOMALY_Z:
            if cur is not None and (cur["device_id"], cur["metric"]) == key:
                cur["resolved"] = True
                cur = None
            continue
        contiguous = (cur is not None and (cur["device_id"], cur["metric"]) == key
                      and _day_no(r["day"]) - _day_no(cur["day_to"]) == 1)
        if contiguous:
            cur["day_to"] = r["day"]
            cur["windows"] += 1
            cur["max_z"] = max(cur["max_z"], z)
            if z >= SEVERE_Z:
                if cur["_severe"] and _day_no(r["day"]) - _day_no(cur["_severe"]) == 1:
                    cur["critical"] = True
                cur["_severe"] = r["day"]
        else:
            if cur is not None and (cur["device_id"], cur["metric"]) == key:
                cur["resolved"] = True
            cur = {
                "kind": "anomaly", "alert_key": f"anomaly:{r['device_id']}:{r['metric']}:{r['day']}",
                "edge_id": r["edge_id"], "device_id": r["device_id"], "metric": r["metric"],
                "day": r["day"], "day_to": r["day"], "mean": r["mean"], "z": r["z"],
                "k": r["k"], "label": r["label"], "unit": r["unit"],
                "windows": 1, "max_z": z, "critical": False, "resolved": False,
                "_severe": r["day"] if z >= SEVERE_Z else None,
            }
            runs.append(cur)

    for a in runs:
        a.pop("_severe", None)

    # 边掉线：2 小时没有上报，比数值漂移更需要处理
    device_name = {d["device_id"]: d["device_id"]
                   for d in (devices_rows if devices_rows is not None else devices())}
    for e in (edges_rows if edges_rows is not None else edges()):
        last = e.get("last_seen") or 0
        if now - last <= stale_ms:
            continue
        runs.append({
            "kind": "stale", "alert_key": f"stale:{e['edge_id']}:{last}",
            "edge_id": e["edge_id"], "device_id": "", "metric": "__stale__",
            "day": None, "day_to": None, "mean": None, "z": None, "k": None,
            "label": "边节点掉线", "unit": "", "windows": 0,
            "max_z": 0, "critical": True, "resolved": False, "last_seen": last,
        })

    states = _states()
    for a in runs:
        st = states.get(a["alert_key"]) or {}
        muted = bool(st.get("muted_until")) and _to_ms(st["muted_until"]) > now
        a["severity"] = "critical" if a["critical"] else "notice"
        a["state"] = ("muted" if muted
                      else "resolved" if a["resolved"]
                      else "acked" if st.get("acked_at") else "pending")
        a["device_name"] = device_name.get(a["device_id"], a["device_id"])
        a["acked_at"] = st.get("acked_at")
        a["acked_by"] = st.get("acked_by")
        a["muted_until"] = st.get("muted_until")
        a["mute_reason"] = st.get("mute_reason")

    order = {"critical": 0, "notice": 1}
    rank = {"pending": 0, "acked": 1, "muted": 2, "resolved": 3}
    runs.sort(key=lambda a: (rank[a["state"]], order[a["severity"]], -(
        a["last_seen"] or 0 if a["kind"] == "stale" else _day_no(a["day"]) * DAY_MS)))
    return runs


def _to_ms(value: Any) -> int:
    """_plain 已经把 datetime 换成毫秒，这里只需兜住 None 和意外类型。"""
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, dt.datetime):
        return int(value.timestamp() * 1000)
    return 0


def set_alert_state(key: str, actor: str, acked: bool = False,
                    mute_hours: int = 0, reason: str = "") -> None:
    now = now_ms()
    with connect() as conn:
        conn.execute(
            """INSERT INTO alert_state(alert_key, acked_at, acked_by, muted_until,
                                       mute_reason, updated_at)
               VALUES(%s,%s,%s,%s,%s,%s)
               ON CONFLICT(alert_key) DO UPDATE SET
                 acked_at=COALESCE(EXCLUDED.acked_at, alert_state.acked_at),
                 acked_by=COALESCE(EXCLUDED.acked_by, alert_state.acked_by),
                 muted_until=COALESCE(EXCLUDED.muted_until, alert_state.muted_until),
                 mute_reason=COALESCE(EXCLUDED.mute_reason, alert_state.mute_reason),
                 updated_at=EXCLUDED.updated_at""",
            (key, _ms(now) if acked else None, actor if acked else None,
             _ms(now + mute_hours * 3600_000) if mute_hours else None,
             reason or None, _ms(now)))
        if acked:
            _audit(conn, actor, "alert.ack", key, {})
        if mute_hours:
            _audit(conn, actor, "alert.mute", key, {"hours": mute_hours, "reason": reason})


def clear_alert_mute(key: str) -> None:
    with connect() as conn:
        conn.execute(
            """UPDATE alert_state SET muted_until=NULL, mute_reason=NULL, updated_at=%s
               WHERE alert_key=%s""", (_ms(now_ms()), key))
        _audit(conn, "admin", "alert.unmute", key, {})


def wordcloud(scope: str | None, days: int, today: str) -> list[dict[str, Any]]:
    sql = ("SELECT word, SUM(count) AS count FROM word_freq WHERE day>=%s"
           " AND scope IN (SELECT edge_id FROM edges WHERE group_analysis)")
    args: list[Any] = [_shift(today, -(days - 1))]
    if scope:
        sql += " AND scope=%s"; args.append(scope)
    sql += " GROUP BY word ORDER BY count DESC LIMIT 40"
    with connect() as conn:
        return [_row(r) for r in conn.execute(sql, args)]


def _shift(day: str, delta: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=delta)).isoformat()


def reports(limit: int = 30) -> list[dict[str, Any]]:
    """同 (scope, scope_id, 周期, 任务) 只返回最新一份。

    缓存只保 24 h，过了就允许重新生成，旧记录留在库里但不再刷列表——
    否则同一周期点几次「重新生成」，列表就全是同一条。
    """
    with connect() as conn:
        rows = conn.execute(
            """SELECT * FROM (
                   SELECT DISTINCT ON (scope, COALESCE(scope_id,''), period_start, period_end,
                                       COALESCE(content::jsonb->>'task','weekly_narrative'))
                          id, scope, scope_id, period_start, period_end, model, prompt_hash,
                          tokens_in, tokens_out, status, created_at,
                          COALESCE(content::jsonb->>'task','weekly_narrative') AS task
                   FROM ai_reports
                   ORDER BY scope, COALESCE(scope_id,''), period_start, period_end,
                            COALESCE(content::jsonb->>'task','weekly_narrative'), created_at DESC
               ) latest
               ORDER BY created_at DESC LIMIT %s""",
            (limit,)).fetchall()
    return [_row(r) for r in rows]


def report(report_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM ai_reports WHERE id=%s", (report_id,)).fetchone()
    if not r:
        return None
    d = _row(r)
    d["content"] = json.loads(d["content"])
    return d


def find_report(scope: str, scope_id: str | None, period_end: str,
                prompt_hash: str, since_ms: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """SELECT id, model, status FROM ai_reports
               WHERE scope=%s AND COALESCE(scope_id,'')=COALESCE(%s,'')
                 AND period_end=%s AND prompt_hash=%s AND created_at>=%s
               ORDER BY id DESC LIMIT 1""",
            (scope, scope_id, period_end, prompt_hash, _ms(since_ms))).fetchone()
    return _row(row)


def save_report(scope: str, scope_id: str | None, period_start: str, period_end: str,
                model: str, prompt_hash: str, content: dict[str, Any],
                tokens_in: int, tokens_out: int, status: str = "ok") -> int:
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO ai_reports(scope, scope_id, period_start, period_end, model,
               prompt_hash, content, tokens_in, tokens_out, status, created_at)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (scope, scope_id, period_start, period_end, model, prompt_hash,
             json.dumps(content, ensure_ascii=False), tokens_in, tokens_out, status,
             _ms(now_ms())))
        return int(cur.fetchone()["id"])


def audit_log(limit: int = 20) -> list[dict[str, Any]]:
    with connect() as conn:
        return [_row(r) for r in conn.execute(
            "SELECT * FROM audit ORDER BY created_at DESC LIMIT %s", (limit,))]
