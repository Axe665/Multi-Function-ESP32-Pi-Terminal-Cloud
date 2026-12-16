"""云端 API。公网上只应暴露 /ingest/edge-report 与 /health，其余仅内网。"""
from __future__ import annotations

import asyncio
import datetime as dt
import os
import re
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import ValidationError

from . import ai, auth, config, gpu, mdns, models, queue, store

router = APIRouter(prefix="/api/v1")


def admin_guard(request: Request,
                authorization: str | None = Header(default=None)) -> None:
    """放行只有三种：bearer 令牌、登录会话、或没配任何凭据（本机/内网默认开放）。

    配了口令或令牌才开始拦；「没配」等于「不用鉴权」，和边仓一致。
    """
    if config.ADMIN_TOKEN and authorization == f"Bearer {config.ADMIN_TOKEN}":
        store.audit("admin", "auth.token", request.url.path, {})
        return
    if auth.required():
        if auth.check_session(request.cookies.get(auth.COOKIE)):
            return
        raise HTTPException(401, "需要登录")
    if config.ADMIN_TOKEN:
        raise HTTPException(401, "需要管理员令牌")
    return


def edge_guard(request: Request,
               authorization: str | None = Header(default=None)) -> str:
    """返回客户端证书的 CN（没有就返回空串）。

    8443 上的证书链已经由 Caddy 验过，CN 是可信身份；没有证书时才退回共享令牌。
    """
    subject = request.headers.get("x-client-cn", "")
    match = re.search(r"CN=([^,]+)", subject)
    if match:
        return match.group(1).strip()
    if config.EDGE_TOKEN and authorization == f"Bearer {config.EDGE_TOKEN}":
        return ""
    if config.DEMO_OPEN:
        return ""
    raise HTTPException(
        403,
        "边上报告未鉴权：走 8443 的 mTLS，或配置 CLOUD_EDGE_TOKEN；"
        "本机演示可显式设 CLOUD_DEMO_OPEN=1",
    )


admin = [Depends(admin_guard)]


@router.get("/auth/config", dependencies=admin)
def auth_config() -> dict[str, Any]:
    return auth.config_state()


@router.get("/auth/totp", dependencies=admin)
def auth_new_totp() -> dict[str, str]:
    return auth.new_totp()


@router.put("/auth/config", dependencies=admin)
def auth_config_put(body: dict[str, Any], request: Request,
                    response: Response) -> dict[str, Any]:
    # 已经启用时必须报出当前口令：拿到一个会话不等于能换掉口令
    if auth.required() and not auth.check_password(str(body.get("current") or "")):
        raise HTTPException(401, "当前口令不正确")
    try:
        # totp 缺省 = 沿用现有密钥；显式传空串才是清除
        totp = body.get("totp")
        auth.set_credentials(str(body.get("password") or ""),
                             None if totp is None else str(totp))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if auth.required():
        # 口令变了，旧 cookie 的签名已经不匹配；给当前浏览器换一张新的
        _set_session_cookie(request, response, auth.issue_session())
    else:
        response.delete_cookie(auth.COOKIE, path="/")
    return auth.config_state()


def _raw_hits(node: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            p = f"{path}.{k}" if path else k
            if k in models.RAW_KEYS and p not in ("privacy.raw",):
                hits.append(p)
            hits.extend(_raw_hits(v, p))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            hits.extend(_raw_hits(v, f"{path}[{i}]"))
    return hits


@router.get("/auth/state")
def auth_state(request: Request) -> dict[str, Any]:
    return auth.state(request.cookies.get(auth.COOKIE))


def _set_session_cookie(request: Request, response: Response, token: str) -> None:
    # Caddy 在前面终止 TLS，容器里 request.url.scheme 恒为 http；
    # api 端口没发布到宿主、只有 Caddy 连得到，所以 X-Forwarded-Proto 可信。
    secure = (request.url.scheme == "https"
              or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https")
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax",
                        secure=secure, max_age=auth.SESSION_TTL, path="/")


@router.post("/auth/login")
def auth_login(body: dict[str, Any], request: Request, response: Response) -> dict[str, Any]:
    # 失败计数按来源 IP 记；uvicorn 配了 --forwarded-allow-ips，XFF 是 Caddy 写的
    xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = xff or (request.client.host if request.client else "")
    result = auth.login(str(body.get("password", "")), str(body.get("code", "")), ip)
    if not result["ok"]:
        # 锁定期间回 429，前端能显示还要等多久
        raise HTTPException(429 if result.get("wait") else 401, result["error"])
    _set_session_cookie(request, response, result["token"])
    return {"ok": True}


@router.post("/auth/logout")
def auth_logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


def _is_low_k(row: Any) -> bool:
    """k 不是整数就交给模型校验，别在这里替它判断。"""
    if not isinstance(row, dict):
        return False
    try:
        return int(row.get("k")) < config.K_MIN
    except (TypeError, ValueError):
        return False


@router.post("/ingest/edge-report")
def ingest(body: dict[str, Any], cn: str = Depends(edge_guard)) -> dict[str, Any]:
    # 证书 CN 就是边身份：不匹配就不许写别人的边、别人的设备
    if cn and cn != str(body.get("edge_id", "")):
        store.audit("edge", "ingest.cn_mismatch", body.get("edge_id", "?"), {"cn": cn})
        raise HTTPException(403, "证书 CN 与 edge_id 不一致")

    hits = _raw_hits(body)
    if hits:
        store.bump("raw_rejected_local")
        store.audit("edge", "ingest.reject", body.get("edge_id", "?"), {"fields": hits[:5]})
        raise HTTPException(422, {"code": "RAW_PAYLOAD_REJECTED",
                                  "message": "云端只接受 L2 聚合，不接受原始字段",
                                  "fields": hits[:5]})
    # k 门槛与边一致按行丢：整份拒收会让一条低 k 桶把同批合格行一起打回。
    # 丢弃计数/审计延后到 ingest_report 的非重复事务里，重复上报不重复记账
    rows = body.get("telemetry_daily")
    dropped = 0
    if isinstance(rows, list):
        kept = [r for r in rows if not _is_low_k(r)]
        dropped = len(rows) - len(kept)
        if dropped:
            body = {**body, "telemetry_daily": kept}
    try:
        msg = models.EdgeReport.model_validate(body)
    except ValidationError as e:
        store.audit("edge", "ingest.invalid", body.get("edge_id", "?"),
                    {"errors": e.errors(include_url=False, include_context=False)[:3]})
        raise HTTPException(422, {"code": "SCHEMA_INVALID",
                                  "errors": e.errors(include_url=False, include_context=False)[:5]})

    counters = {
        # 这两个数字是边自报的，单独记；审计页要分开展示，不能拿来当云侧的拦截证据
        "reported_suppressed": msg.privacy.suppressed_buckets,
        "reported_raw_rejected": msg.privacy.raw_rejected,
        "rows_ingested": len(msg.telemetry_daily),
    }
    audits: list[tuple[str, str, str, dict[str, Any]]] = []
    if dropped:
        counters["suppressed_buckets"] = dropped
        audits.append(("edge", "ingest.suppressed", msg.edge_id,
                       {"rows": dropped, "k_min": config.K_MIN}))
    audits.append(("edge", "ingest.accept", msg.edge_id,
                   {"report_id": msg.report_id, "rows": len(msg.telemetry_daily)}))
    result = store.ingest_report(msg.model_dump(by_alias=True), counters=counters, audits=audits)
    return {"accepted": True, "duplicate": result["duplicate"],
            "report_id": msg.report_id, "rows": result["rows"]}


@router.get("/meta", dependencies=admin)
def meta() -> dict[str, Any]:
    """指标字典来自已入库的数据：换了模块，下拉框自动多一项。"""
    return {
        "metrics": [{"key": r["metric"], "label": r["label"], "unit": r["unit"],
                     "module_id": r["module_id"], "devices": r["devices"]}
                    for r in store.metric_labels()],
        "ai_mode": config.AI_MODE, "k_min": config.K_MIN,
        "cloud_name": config.CLOUD_NAME, "cloud_id": config.CLOUD_ID,
    }


# ---------------------------------------------------------------- 总览

@router.get("/overview", dependencies=admin)
def overview() -> dict[str, Any]:
    now = store.now_ms()
    es = store.edges()
    ds = store.devices()
    off_edges = [e["edge_id"] for e in es if not e.get("group_analysis", True)]
    visible_devices = [d for d in ds if d.get("group_analysis", True)]
    online_edges = [e for e in es if e["last_seen"] and now - e["last_seen"] < 2 * 3600_000]
    online_devices = [d for d in ds if d["online"]]

    today = dt.date.today()
    week_ago = (today - dt.timedelta(days=6)).isoformat()
    rows = [r for r in store.daily_rows(4000) if r["day"] >= week_ago]
    # 完整率按「设备日」算：一台设备一天有数据才算完整，缺一台也能看见
    device_days = {(r["device_id"], r["day"]) for r in rows}
    complete = len(device_days) / max(1, len(visible_devices) * 7) * 100
    # 每天一张完整率，给总览画 7 点走势；缺口出现在哪天比一个总数有用
    days = [(today - dt.timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    completeness_days = [
        round(len({r["device_id"] for r in rows if r["day"] == d}) / max(1, len(visible_devices)) * 100)
        for d in days]

    alerts = store.advice(risk="alert", limit=200)
    top: dict[str, dict] = {}
    for a in alerts:
        key = a["text"]
        top.setdefault(key, {"text": key, "count": 0, "edge": a["edge_id"],
                             "device": a["device_id"], "risk": a["risk"]})
        top[key]["count"] += 1
    alerts_top = sorted(top.values(), key=lambda x: -x["count"])[:5]

    feed = store.alert_feed(days=30, edges_rows=es, devices_rows=ds)
    open_alerts = [a for a in feed if a["state"] in ("pending", "acked", "muted")]
    pending_alerts = [a for a in open_alerts if a["state"] == "pending"]
    critical = sum(1 for a in pending_alerts if a["severity"] == "critical")
    notice = sum(1 for a in pending_alerts if a["severity"] == "notice")
    status_level = "critical" if critical else "notice" if notice else "ok"

    latest = store.reports(1)
    counter = store.counters()
    # 文档 §6.2：原始字段上报要「拒收并告警」，不能只留一个计数
    system_alerts = []
    if store.audit_since("ingest.reject", now - 86_400_000):
        system_alerts.append({"scope": "cloud", "kind": "raw_payload", "severity": "critical",
                              "text": "近 24 小时有原始字段上报被拒收"})
    return {
        "status": {
            "level": status_level,
            "critical": critical,
            "notice": notice,
            "acked": sum(1 for a in open_alerts if a["state"] == "acked"),
            "muted": sum(1 for a in open_alerts if a["state"] == "muted"),
            "stale_edges": sum(1 for a in pending_alerts if a["kind"] == "stale"),
            "top": pending_alerts[:3],
        },
        "completeness_delta": round(completeness_days[-1] - sum(completeness_days[:-1]) / 6, 1) if completeness_days else 0,
        "cloud_id": config.CLOUD_ID, "cloud_name": config.CLOUD_NAME,
        "generated_at": now,
        "edges_total": len(es), "edges_online": len(online_edges),
        "devices_total": len(ds), "devices_online": len(online_devices),
        "group_analysis_off": off_edges,
        "completeness_7d": round(complete, 1),
        "completeness_days": completeness_days,
        "rows_7d": len(rows),
        "alerts_total": len(alerts),
        "alerts_top": alerts_top,
        # 系统级告警（原始字段上报被拒收等），与按设备聚合的 alerts_top 不是一回事
        "alerts": system_alerts,
        "k_min_seen": min([r["k"] for r in rows] or [0]),
        "reported_suppressed": counter.get("reported_suppressed", 0),
        "reported_raw_rejected": counter.get("reported_raw_rejected", 0),
        "latest_ai": latest[0] if latest else None,
        "ai_mode": config.AI_MODE,
        "edges": es,
    }


@router.get("/alerts", dependencies=admin)
def alerts(days: int = Query(default=30, ge=1, le=90),
           state: str = Query(default="open")) -> list[dict[str, Any]]:
    rows = store.alert_feed(days=days)
    if state == "open":
        rows = [r for r in rows if r["state"] in ("pending", "acked", "muted")]
    return rows


def _alert_key(body: dict[str, Any]) -> str:
    key = str(body.get("key") or "")
    if not key:
        raise HTTPException(422, "需要 key")
    return key


@router.post("/alerts/ack", dependencies=admin)
def ack_alert(body: dict[str, Any]) -> dict[str, Any]:
    key = _alert_key(body)
    store.set_alert_state(key, "admin", acked=True)
    return {"ok": True}


@router.post("/alerts/mute", dependencies=admin)
def mute_alert(body: dict[str, Any]) -> dict[str, Any]:
    key = _alert_key(body)
    reason = str(body.get("reason") or "").strip()
    hours = int(body.get("hours") or 0)
    if not reason:
        raise HTTPException(422, "静音需要填写理由")
    if hours <= 0:
        raise HTTPException(422, "静音需要有效期")
    store.set_alert_state(key, "admin", mute_hours=hours, reason=reason)
    return {"ok": True}


@router.post("/alerts/unmute", dependencies=admin)
def unmute_alert(body: dict[str, Any]) -> dict[str, Any]:
    key = _alert_key(body)
    store.clear_alert_mute(key)
    return {"ok": True}


@router.get("/edges", dependencies=admin)
def edges() -> list[dict[str, Any]]:
    today = (dt.date.today() - dt.timedelta(days=6)).isoformat()
    rows = [r for r in store.daily_rows(4000) if r["day"] >= today]
    devices_by_edge: dict[str, list[dict[str, Any]]] = {}
    for d in store.devices():
        devices_by_edge.setdefault(d["edge_id"], []).append(d)
    out = []
    for e in store.edges():
        erows = [r for r in rows if r["edge_id"] == e["edge_id"]]
        metrics = sorted({r["metric"] for r in erows})
        out.append({**e,
                    "days": len({r["day"] for r in erows}),
                    "metrics": metrics,
                    "k_min": min([r["k"] for r in erows] or [0]),
                    "devices_list": devices_by_edge.get(e["edge_id"], [])})
    return out


@router.get("/devices", dependencies=admin)
def devices(edge: str | None = None) -> list[dict[str, Any]]:
    today = (dt.date.today() - dt.timedelta(days=6)).isoformat()
    rows = [r for r in store.daily_rows(4000) if r["day"] >= today]
    out = []
    for d in store.devices(edge):
        drows = [r for r in rows if r["device_id"] == d["device_id"]]
        out.append({**d,
                    "days": len({r["day"] for r in drows}),
                    "metrics": sorted({r["metric"] for r in drows}),
                    "k_min": min([r["k"] for r in drows] or [0])})
    return out


@router.get("/series", dependencies=admin)
def series(metric: str, edge: str | None = None, device: str | None = None) -> dict[str, Any]:
    pts = store.series(edge, device, metric)
    return {"metric": metric, "points": pts,
            "k_min": min([p["k"] for p in pts] or [0])}


@router.get("/heatmap", dependencies=admin)
def heatmap(edge: str, device: str, metric: str) -> dict[str, Any]:
    return {"metric": metric, "cells": store.heatmap(edge, device, metric)}


@router.get("/wordcloud", dependencies=admin)
def wordcloud(days: int = Query(default=7, ge=1, le=30), scope: str | None = None) -> dict[str, Any]:
    return {"words": store.wordcloud(scope, days, dt.date.today().isoformat())}


@router.get("/advice", dependencies=admin)
def advice(edge: str | None = None, risk: str | None = None,
           limit: int = Query(default=40, ge=1, le=200)) -> list[dict[str, Any]]:
    # 展示前再过一遍脱敏：这是兜底，不能替代端侧脱敏（见 ai.scrub）
    return [{**a, "text": ai.scrub(a["text"])} for a in store.advice(edge, risk, limit)]


@router.get("/daily/counts", dependencies=admin)
def daily_counts(days: int = Query(default=7, ge=1, le=30),
                 edge: str | None = None) -> list[dict[str, Any]]:
    return store.daily_counts(days, edge)


@router.get("/daily", dependencies=admin)
def daily(edge: str | None = None, limit: int = Query(default=40, ge=1, le=500)) -> list[dict[str, Any]]:
    return store.daily_rows(limit, edge)


@router.get("/compare", dependencies=admin)
def compare(metric: str, scope: str = Query(default="edges", pattern="^(edges|devices)$")) -> dict[str, Any]:
    """同一指标横向对比：多边或多设备，都以首日为 100。"""
    rollup = queue.cache_get("rollup:edges") or {}
    if scope == "devices":
        grouped = store.series_grouped(metric, "device")
        out = []
        for d in store.devices():
            if not d.get("group_analysis", True):
                continue
            pts = grouped.get((d["edge_id"], d["device_id"]))
            if not pts:
                continue
            base = pts[0]["mean"] or 1
            out.append({
                "edge_id": d["edge_id"], "device_id": d["device_id"],
                "name": d["device_id"],
                "points": [{"day": p["day"], "value": p["mean"],
                            "index": round(p["mean"] / base * 100, 1)} for p in pts],
                "k_min": min(p["k"] for p in pts),
            })
        days = sorted({p["day"] for s in out for p in s["points"]})
        return {"metric": metric, "scope": "devices", "devices": out,
                "days": days, "rollup": {}}

    grouped = store.series_grouped(metric, "edge")
    es = store.edges()
    out = []
    for e in es:
        pts = grouped.get((e["edge_id"],))
        if not pts:
            continue
        base = pts[0]["mean"] or 1
        out.append({
            "edge_id": e["edge_id"], "name": e["name"],
            "points": [{"day": p["day"], "value": p["mean"],
                        "index": round(p["mean"] / base * 100, 1)} for p in pts],
            "k_min": min(p["k"] for p in pts),
        })
    days = sorted({p["day"] for s in out for p in s["points"]})
    return {"metric": metric, "scope": "edges", "edges": out, "days": days,
            "rollup": (rollup.get("edges") or {}) if isinstance(rollup, dict) else {}}


# ---------------------------------------------------------------- AI 报告

@router.get("/ai/reports", dependencies=admin)
def ai_reports(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    return store.reports(limit)


@router.get("/ai/reports/{report_id}", dependencies=admin)
def ai_report(report_id: int) -> dict[str, Any]:
    r = store.report(report_id)
    if not r:
        raise HTTPException(404, "报告不存在")
    r["content"] = ai.scrub_content(r["content"])
    return r


class _Flight:
    __slots__ = ("finished", "out", "error", "waiters")

    def __init__(self) -> None:
        self.finished = False
        self.out: dict[str, Any] | None = None
        # 存异常的类型/参数/消息，每个等待者各自重建实例，不共享异常对象
        self.error: tuple[type[BaseException], tuple[Any, ...], str] | None = None
        self.waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Future]] = []


_flights_lock = threading.Lock()
_flights: dict[tuple, _Flight] = {}


def _wake_waiter(fut: asyncio.Future) -> None:
    if not fut.done():
        fut.set_result(None)


def _finish_flight(key: tuple, flight: _Flight, out: dict[str, Any] | None,
                   error: tuple[type[BaseException], tuple[Any, ...], str] | None) -> None:
    with _flights_lock:
        flight.out = out
        flight.error = error
        flight.finished = True
        if _flights.get(key) is flight:
            _flights.pop(key, None)
        waiters, flight.waiters = flight.waiters, []
    for loop, fut in waiters:
        try:
            loop.call_soon_threadsafe(_wake_waiter, fut)
        except RuntimeError:  # 事件循环已关闭
            pass


def _run_flight(key: tuple, flight: _Flight, scope: str, scope_id: str | None,
                task: str, mode: str | None, period: list[str] | None) -> None:
    try:
        out = queue.submit("generate_report", scope, scope_id, task, mode, period, wait=120)
    except BaseException as exc:  # noqa: BLE001 —— 后台线程也要唤醒等待者
        _finish_flight(key, flight, None, (type(exc), exc.args, str(exc)))
        if not isinstance(exc, Exception):
            raise
        return
    _finish_flight(key, flight, out, None)


def _restore_error(snap: tuple[type[BaseException], tuple[Any, ...], str]) -> BaseException:
    cls, args, message = snap
    try:
        return cls(*args)
    except Exception:  # noqa: BLE001
        return RuntimeError(message)


async def _submit_report(scope: str, scope_id: str | None, task: str,
                         mode: str | None, period: list[str] | None) -> dict[str, Any]:
    """同参数并发请求只真正提交一次模型任务，其余等同一份结果。

    提交跑在独立线程里：某个请求被取消只取消它自己的等待，不取消共享工作、
    也不影响其他等待者。
    """
    key = (scope, scope_id or "", task, str(mode), tuple(period) if period else None)
    loop = asyncio.get_running_loop()
    waiter: asyncio.Future = loop.create_future()
    start = False
    with _flights_lock:
        flight = _flights.get(key)
        if flight is None:
            flight = _Flight()
            _flights[key] = flight
            start = True
        flight.waiters.append((loop, waiter))
    if start:
        threading.Thread(target=_run_flight,
                         args=(key, flight, scope, scope_id, task, mode, period),
                         name="ai-report", daemon=True).start()
    try:
        await waiter
    except asyncio.CancelledError:
        with _flights_lock:
            try:
                flight.waiters.remove((loop, waiter))
            except ValueError:
                pass
        raise
    with _flights_lock:
        out, err = flight.out, flight.error
    if err is not None:
        raise _restore_error(err)
    return out or {}


def _after_fork_child() -> None:
    """子进程里线程都消失了，锁必须换新的，避免继承到被持有的锁。"""
    global _flights_lock, _flights, _gpu_lock, _gpu_cache
    _flights_lock = threading.Lock()
    _flights = {}
    _gpu_lock = threading.Lock()
    _gpu_cache = {"at": 0.0, "value": None}


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_child)


@router.post("/ai/reports", dependencies=admin)
async def ai_generate(body: dict[str, Any]) -> dict[str, Any]:
    scope = body.get("scope", "fleet")
    if scope not in {"fleet", "edge", "device"}:
        raise HTTPException(400, "scope 只能是 fleet / edge / device")
    scope_id = body.get("scope_id")
    if scope != "fleet" and not scope_id:
        raise HTTPException(400, "edge / device 必须给 scope_id")
    mode = body.get("mode", config.AI_MODE)
    # 模式 A 会把 L2 发去公有 API，不能让一次请求就切过去
    if "mode" in body and str(mode) != "rules" and not config.ALLOW_MODE_SWITCH:
        raise HTTPException(400, "模式 A 必须由部署方在配置里开启"
                                 "（CLOUD_ALLOW_MODE_SWITCH=1）；接口只能切到 rules")
    task = body.get("task", "weekly_narrative")
    if task not in ai.TASKS:
        raise HTTPException(400, f"task 只能是 {'/'.join(ai.TASKS)}")
    # 文档 §6.5：POST 可带 period（from/to），不传就用最近 7 天
    period = body.get("period")
    if period is not None:
        try:
            start, end = dt.date.fromisoformat(period["from"]), dt.date.fromisoformat(period["to"])
        except (KeyError, TypeError, ValueError) as e:
            raise HTTPException(400, "period 必须是 {from: YYYY-MM-DD, to: YYYY-MM-DD}") from e
        if start > end:
            raise HTTPException(400, "period.from 不能晚于 period.to")
        period = [start.isoformat(), end.isoformat()]
    # 文档 §6.1：AI 报告在 worker 里生成。等不及就返回 job_id，前端再查。
    # queue.submit 是阻塞的（最长 120s），丢到线程里，别占同步路由的线程池
    out = await _submit_report(scope, scope_id, task, mode, period)
    if out["status"] == "done":
        result = dict(out["result"])
        result["content"] = ai.scrub_content(result.get("content") or {})
        return result
    if out["status"] == "failed":
        raise HTTPException(500, f"报告生成失败：{out.get('error', '')}")
    return {"queued": True, "job_id": out["job_id"], "scope": scope, "task": task}


@router.post("/ai/advice")
def ai_advice(body: dict[str, Any], request: Request,
              authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """边 → 云：为一条 L1-out 脱敏趋势写一句建议（方案 §4.3-3 / §4.5）。

    调用方是边，不是管理员：走 8443 的 mTLS（CN 可信）或 EDGE_TOKEN。
    L1-out 只进本地 Ollama（§6.3）：模式 A 一律拒绝，避免 L1 出门。
    生成或校验失败返回 503，边据此回退规则模板，端再回退本地建议。
    """
    edge_cn = edge_guard(request, authorization)
    if config.AI_MODE != "local":
        store.audit("edge", "ai.advice.reject", "mode",
                    {"ai_mode": config.AI_MODE, "code": "AI_MODE_NOT_LOCAL"})
        raise HTTPException(409, {"code": "AI_MODE_NOT_LOCAL",
                                  "message": "L1-out 只进本地模型；模式 A 不接收 L1"})
    hits = _raw_hits(body)
    if hits:
        store.bump("raw_rejected_local")
        store.audit("edge", "ai.advice.reject", str(body.get("request_id") or "?"),
                    {"fields": hits[:5], "code": "RAW_PAYLOAD_REJECTED"})
        raise HTTPException(422, {"code": "RAW_PAYLOAD_REJECTED",
                                  "message": "L1-out 请求体里不允许出现原始字段",
                                  "fields": hits[:5]})
    try:
        req = models.ModelRequest.model_validate(body)
    except ValidationError as e:
        store.audit("edge", "ai.advice.reject", str(body.get("request_id") or "?"),
                    {"code": "SCHEMA_INVALID",
                     "errors": e.errors(include_url=False, include_context=False)[:3]})
        raise HTTPException(422, {
            "code": "SCHEMA_INVALID",
            "errors": e.errors(include_url=False, include_context=False)[:5]})

    out = ai.advice(req.model_dump(by_alias=True))
    if not out:
        store.audit("edge", "ai.advice", req.request_id, {"result": "fallback"})
        raise HTTPException(503, {"code": "ADVICE_UNAVAILABLE",
                                  "message": "模型不可用或输出未通过校验，请回退规则模板"})
    store.audit("edge", "ai.advice", req.request_id,
                {"items": len(out["items"]), "model": out.get("model"),
                 "edge": edge_cn or "token"})
    out["request_id"] = req.request_id
    return out


# ---------------------------------------------------------------- 隐私审计

@router.get("/privacy/audit", dependencies=admin)
def privacy_audit() -> dict[str, Any]:
    today = dt.date.today()
    rows = store.daily_rows(4000)
    ks = [r["k"] for r in rows]
    dist: dict[str, int] = {}
    for k in ks:
        # k<5 不应该存在；真出现了要单独看见，不能并进「5」里
        b = "<5" if k < 5 else "5" if k == 5 else "6-7" if k <= 7 else "8-9" if k <= 9 else "10+"
        dist[b] = dist.get(b, 0) + 1
    c = store.counters()
    return {
        "k_min": config.K_MIN,
        "rows": len(rows),
        "k_distribution": dist,
        "k_min_seen": min(ks) if ks else 0,
        # 云侧自己拦的 vs 边自报的，分开写：混在一起就没法证明「0 漏网」
        "raw_rejected_local": c.get("raw_rejected_local", 0),
        "reported_suppressed": c.get("reported_suppressed", 0),
        "reported_raw_rejected": c.get("reported_raw_rejected", 0),
        "rows_ingested": c.get("rows_ingested", 0),
        "report_count": len(store.reports(500)),
        "exports": [a for a in store.audit_log(50) if a["action"].startswith("export")],
        "audit": store.audit_log(10),
        "retention_days": config.RETENTION_DAYS,
        "fields_kept": ["mean", "slope", "z", "n_subjects", "n_samples", "k", "day"],
        "fields_rejected": list(sorted(models.RAW_KEYS)),
    }


_gpu_cache: dict[str, Any] = {"at": 0.0, "value": None}
_gpu_lock = threading.Lock()


def _gpu_status() -> dict[str, Any]:
    """nvidia-smi 子进程很贵，健康检查 60s 内复用上次结果；刷新期持锁防踩踏。"""
    with _gpu_lock:
        now = time.monotonic()
        cached = _gpu_cache["value"]
        if cached is not None and now - _gpu_cache["at"] < 60:
            return dict(cached)
        value = gpu.status()
        _gpu_cache.update(at=time.monotonic(), value=value)
        return dict(value)


@router.get("/health")
def health() -> dict[str, Any]:
    try:
        with store.connect() as conn:
            row = conn.execute(
                "SELECT (SELECT COUNT(*) FROM edges) AS edges,"
                " (SELECT COUNT(*) FROM devices) AS devices,"
                " COALESCE((SELECT jsonb_object_agg(key, value) FROM counters),"
                "          '{}'::jsonb) AS counters").fetchone()
        counters = row["counters"] if isinstance(row["counters"], dict) else {}
        counts = {"edges": row["edges"], "devices": row["devices"]}
        db = "ok"
    except Exception:  # noqa: BLE001
        counters, counts = {}, {"edges": 0, "devices": 0}
        db = "fail"
    return {
        "ok": db == "ok", "cloud_id": config.CLOUD_ID, "db": db,
        "demo": config.DEMO, "build": config.BUILD,
        "edge_token": "set" if config.EDGE_TOKEN else "open",
        "admin_token": "set" if config.ADMIN_TOKEN else "open",
        "ai_mode": config.AI_MODE,
        # 不再回 Ollama 地址、队列名这类内网拓扑，扫描者拿不到攻击线索
        "gpu": _gpu_status(),
        "model": ai.model_status() if config.AI_MODE == "local" else None,
        "edges": counts["edges"], "devices": counts["devices"],
        "ingested_rows": counters.get("rows_ingested", 0),
        "auth_required": auth.required(),
        "api_tokens_used": counters.get("api_tokens", 0),
        "api_budget": config.API_BUDGET_TOKENS,
        "mdns": {"on": mdns.mdns.status().get("on", False)},
        # 备份与演练的结果要能被看见，不然「每周加密」失败了也没人知道
        "backup": {
            "ok": counters.get("backup_ok", 0),
            "fail": counters.get("backup_fail", 0),
            "encrypt_fail": counters.get("backup_encrypt_fail", 0),
            "drill_ok": counters.get("backup_drill_ok", 0),
            "drill_fail": counters.get("backup_drill_fail", 0),
        },
    }
