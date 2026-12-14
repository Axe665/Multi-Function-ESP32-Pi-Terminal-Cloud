"""云入口：python3 -m cloud.main 或 uvicorn cloud.main:app。"""
from __future__ import annotations

import contextlib
import os
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, auth, config, mdns, store

DESCRIPTION = """\
私有云：接收边节点上报的日聚合与建议文本，做跨边对比、AI 解读与隐私审计。

- 只接受 k≥5 的 L2 聚合；出现 userId/原始值序列即 422 并计数
- AI 默认走本地 Ollama；公有 API 需显式开启且只收 k≥5 聚合
"""


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    # 定时任务在 worker 进程里（cloud.worker），api 只接请求
    # 没配凭据时管理接口是开放的：按内网单机定位，开服时明确说一句
    if not auth.required():
        print("auth: 未配置管理员口令，管理接口对本机/内网开放", flush=True)
    import asyncio
    await asyncio.to_thread(mdns.mdns.start)
    yield
    await asyncio.to_thread(mdns.mdns.stop)


# 公网入口 + 登录限速：每 IP 每分钟
RATE = {"/api/v1/ingest/edge-report": 60, "/api/v1/health": 120,
        "/api/v1/auth/login": 60}
_hits: dict[tuple[str, str], list[float]] = {}
_last_prune = 0.0


def create_app() -> FastAPI:
    store.init_db()
    # 空库才写演示数据。只看 edges 不够：聚合有数据、边被清过的库也会被清掉
    if os.environ.get("CLOUD_AUTOSEED") == "1" and not any(store.table_counts().values()):
        from . import seed
        seed.generate(14)
    app = FastAPI(title="Modular Terminal Cloud", version="1.0.0",
                  description=DESCRIPTION, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        global _last_prune
        now = time.time()
        if now - _last_prune > 60:
            for k in list(_hits):
                if not any(now - t < 60 for t in _hits[k]):
                    _hits.pop(k, None)
            _last_prune = now
        limit = RATE.get(request.url.path)
        if limit and request.method != "OPTIONS":
            key = (request.url.path, request.client.host if request.client else "-")
            seen = [t for t in _hits.get(key, []) if now - t < 60]
            if len(seen) >= limit:
                return JSONResponse({"detail": "请求过于频繁，稍后再试"}, status_code=429,
                                    headers={"Retry-After": "60"})
            seen.append(now)
            _hits[key] = seen
        return await call_next(request)

    app.include_router(api.router)
    if config.STATIC.is_dir():
        app.mount("/", StaticFiles(directory=config.STATIC, html=True), name="static")
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("cloud.main:app", host="0.0.0.0",
                port=int(os.environ.get("PORT", "8002")), reload=False)
