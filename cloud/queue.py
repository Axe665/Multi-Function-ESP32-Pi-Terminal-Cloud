"""任务队列与缓存：Redis + RQ。

文档 §6.1 的分工是 api 只接请求、worker 干活。没有 Redis（本机调试、
单元测试）时 CLOUD_QUEUE_SYNC=1 让任务就地执行，调用方代码不用分叉。
"""
from __future__ import annotations

import json
import os
import threading
from typing import Any

from . import config

QUEUE_NAME = "cloud"
CONNECT_TIMEOUT = 3.0

_pools_lock = threading.Lock()
_pools: dict[tuple[str, bool, float | None], Any] = {}
_fork_orphans: list[Any] = []


def _after_fork_child() -> None:
    global _pools_lock, _pools
    _fork_orphans.extend(_pools.values())
    _pools = {}
    _pools_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_child)


def _pool(decode_responses: bool, socket_timeout: float | None) -> Any:
    """按当前 REDIS_URL 复用连接池；测试改了 URL 也不串池。"""
    key = (config.REDIS_URL, decode_responses, socket_timeout)
    with _pools_lock:
        for old_key in [k for k in _pools if k[0] != config.REDIS_URL]:
            old = _pools.pop(old_key, None)
            if old is not None:
                try:
                    old.disconnect()
                except Exception:  # noqa: BLE001
                    pass
        pool = _pools.get(key)
        if pool is None:
            from redis import ConnectionPool
            # 显式传 socket_timeout（包括 None）：redis-py 8 的 Connection 默认是
            # DEFAULT_SOCKET_TIMEOUT=5 秒，省略参数会退回 5 秒，把 RQ 3.0 用
            # XREAD BLOCK 等结果的 120 秒截断（api 报 500、worker 其实成功）。
            kwargs: dict[str, Any] = {"decode_responses": decode_responses,
                                      "socket_connect_timeout": CONNECT_TIMEOUT,
                                      "socket_timeout": socket_timeout}
            pool = ConnectionPool.from_url(config.REDIS_URL, **kwargs)
            _pools[key] = pool
        return pool


def redis_conn():
    """队列用的连接。必须是二进制模式（RQ 存的是 pickle）。

    socket_timeout 要显式写 None：redis-py 8 的 Connection 默认参数是
    DEFAULT_SOCKET_TIMEOUT=5 秒，而 RQ 3.0 的 latest_result() 用
    XREAD BLOCK（最长 120 秒）等任务结果，会被这 5 秒截断——api 侧
    收到 redis TimeoutError 回 500，worker 那边任务其实照常跑完。
    """
    from redis import Redis
    return Redis(connection_pool=_pool(False, None))


def cache_conn():
    """缓存/健康检查用的连接：短超时，Redis 挂了页面不能跟着卡。"""
    from redis import Redis
    return Redis(connection_pool=_pool(True, 2))


def queue():
    from rq import Queue
    return Queue(QUEUE_NAME, connection=redis_conn(), default_timeout=300)


def enqueue(name: str, *args: Any, **kwargs: Any) -> Any:
    """返回 RQ Job，或（同步模式/Redis 不可用时）函数结果本身。"""
    from . import jobs

    fn = jobs.JOBS[name]
    if config.QUEUE_SYNC:
        return fn(*args, **kwargs)
    try:
        return queue().enqueue(fn, *args, **kwargs)
    except Exception:  # noqa: BLE001 —— Redis 挂了也不能让页面跟着挂
        return fn(*args, **kwargs)


def submit(name: str, *args: Any, wait: int = 120, **kwargs: Any) -> dict[str, Any]:
    """提交任务，最多等 wait 秒。返回 {status, result} 或 {status, job_id}。"""
    from rq.job import Job

    out = enqueue(name, *args, **kwargs)
    if not isinstance(out, Job):
        return {"status": "done", "result": out}
    done = out.latest_result(timeout=wait)
    if done is None:
        return {"status": "queued", "job_id": out.id}
    if done.exc_string:
        return {"status": "failed", "job_id": out.id,
                "error": str(done.exc_string)[:300]}
    return {"status": "done", "result": done.return_value}


# ---------------------------------------------------------------- 缓存

def cache_get(key: str) -> Any | None:
    try:
        raw = cache_conn().get(key)
        return json.loads(raw) if raw else None
    except Exception:  # noqa: BLE001
        return None


def cache_set(key: str, value: Any, ttl_s: int = 600) -> None:
    try:
        cache_conn().set(key, json.dumps(value, ensure_ascii=False, default=str), ex=ttl_s)
    except Exception:  # noqa: BLE001
        pass


def cache_delete_prefix(prefix: str) -> None:
    """删掉某个前缀的缓存键（例如群组分析开关变化后清 rollup:/words:）。"""
    try:
        conn = cache_conn()
        keys = list(conn.scan_iter(match=f"{prefix}*", count=100))
        if keys:
            conn.delete(*keys)
    except Exception:  # noqa: BLE001 —— 缓存失效失败不能影响写入
        pass


def stats() -> dict[str, Any]:
    """给 /health 用：队列长度、Redis 是否可达。"""
    try:
        from rq import Worker
        conn = redis_conn()
        conn.ping()
        q = queue()
        workers = Worker.all(connection=conn)
        return {"redis": "ok", "queued": len(q),
                "workers": len(workers),
                "worker_names": [w.name for w in workers][:5]}
    except Exception as e:  # noqa: BLE001
        return {"redis": "fail", "error": str(e)[:120]}
