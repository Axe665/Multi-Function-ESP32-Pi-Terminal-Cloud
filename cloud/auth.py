"""管理员登录：口令（+可选 TOTP），会话是 HMAC 签名的 cookie。

单租户、一个管理员账号。凭据优先取设置页写进库里的那一行；库里没有这一行时
才回落到环境变量；库里明确写了 NULL 就是「关闭登录」。没启用时整个模块空转，
/api/v1/auth/state 会告诉前端「不需要登录」。与边仓 edge/auth.py 同构。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import struct
import threading
import time
from typing import Any

from . import config, store

COOKIE = "mt_session"
SESSION_TTL = 12 * 3600
STEP = 30  # TOTP 步长
LABEL = "ModularTerminal-Cloud"
ITERATIONS = 200_000
MIN_PASSWORD = 8

# 登录失败锁定：单 IP 10 分钟内错 5 次就等窗口过去；全站再留一个很宽的兜底。
# 进程内记账够用（单容器单管理员），换 IP 重试也照样受限。
FAIL_MAX = 5
FAIL_WINDOW = 600
GLOBAL_FAIL_MAX = 50
_fails: dict[str, list[float]] = {}


def _prune_fails(now: float) -> None:
    cutoff = now - FAIL_WINDOW
    for ip in list(_fails):
        _fails[ip] = [t for t in _fails[ip] if t >= cutoff]
        if not _fails[ip]:
            del _fails[ip]


def _wait(times: list[float], limit: int, at: float) -> int:
    if len(times) < limit:
        return 0
    return max(1, int(FAIL_WINDOW - (at - times[0])))


def locked_for(ip: str = "", now: float | None = None) -> int:
    """还要锁多少秒；0 表示没锁。"""
    at = time.time() if now is None else now
    _prune_fails(at)
    wait = _wait(_fails.get(ip or "-", []), FAIL_MAX, at)
    if wait:
        return wait
    total = [t for times in _fails.values() for t in times]
    return _wait(sorted(total), GLOBAL_FAIL_MAX, at)


def reset_lockout() -> None:
    _fails.clear()


# ---------------------------------------------------------------- TOTP

def totp(secret: str, at: int | None = None, step: int = STEP, digits: int = 6) -> str:
    """RFC 6238（HMAC-SHA1），与手机上的验证器一致。"""
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    counter = int((at if at is not None else time.time()) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code % (10 ** digits)).zfill(digits)


def totp_step(secret: str, code: str, at: int | None = None, window: int = 1) -> int | None:
    """命中的时间步号；返回步号而不是 bool，才能挡住同一步的第二次登录。"""
    now = at if at is not None else int(time.time())
    for k in range(-window, window + 1):
        step = now // STEP + k
        if hmac.compare_digest(totp(secret, step * STEP), code):
            return step
    return None


def verify_totp(secret: str, code: str, at: int | None = None, window: int = 1) -> bool:
    return totp_step(secret, code, at, window) is not None


# ---------------------------------------------------------------- 凭据

CREDS_TTL = 2.0
_creds_lock = threading.Lock()
_creds_generation = 0
# (monotonic_at, (env_password, env_totp), creds, has_db_row)
_creds_cache: tuple[float, tuple[str, str], dict[str, Any] | None, bool] | None = None


def invalidate_cache() -> None:
    """凭据写入/直接改库后清掉短缓存，并让读库中的旧请求不能回写。"""
    global _creds_cache, _creds_generation
    with _creds_lock:
        _creds_generation += 1
        _creds_cache = None


def _after_fork_child() -> None:
    global _creds_lock, _creds_cache, _creds_generation, _fails
    _creds_lock = threading.Lock()
    _creds_cache = None
    _creds_generation = 0
    _fails = {}


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_child)


def _db_row() -> dict[str, Any] | None:
    return store.get_auth_config()


def _load() -> tuple[dict[str, Any] | None, bool]:
    """当前生效的凭据 + 库里是否有那一行；None = 不需要登录。"""
    global _creds_cache
    key = (config.ADMIN_PASSWORD, config.ADMIN_TOTP)
    with _creds_lock:
        hit = _creds_cache
        generation = _creds_generation
        if hit and hit[1] == key and time.monotonic() - hit[0] < CREDS_TTL:
            return (dict(hit[2]) if hit[2] is not None else None), hit[3]
    row = store.get_auth_config()
    if row is not None:
        if not row.get("password_hash"):
            creds = None                     # 设置页里显式关闭，env 不再生效
        else:
            creds = {"hash": row["password_hash"], "totp": row.get("totp_secret") or "",
                     "source": "db"}
    elif config.ADMIN_PASSWORD:
        creds = {"plain": config.ADMIN_PASSWORD, "totp": config.ADMIN_TOTP or "",
                 "source": "env"}
    else:
        creds = None
    with _creds_lock:
        # 读库期间有人写入/清缓存：丢弃这次旧读，别把失效后的新值覆盖回去
        if _creds_generation == generation:
            _creds_cache = (time.monotonic(), key,
                            dict(creds) if creds is not None else None, row is not None)
    return (dict(creds) if creds is not None else None), row is not None


def _creds() -> dict[str, Any] | None:
    """当前生效的凭据；None = 不需要登录。"""
    return _load()[0]


def required() -> bool:
    return _load()[0] is not None


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${_b64(salt)}${_b64(dk)}"


def verify_hash(stored: str, password: str) -> bool:
    try:
        algo, rounds, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        want = base64.urlsafe_b64decode(digest + "=" * (-len(digest) % 4))
        got = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                  base64.urlsafe_b64decode(salt + "=" * (-len(salt) % 4)),
                                  int(rounds))
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(got, want)


def normalize_totp(secret: str) -> str:
    """验证器里复制出来的密钥常带空格和小写，存之前统一成大写无空格。"""
    return "".join((secret or "").split()).upper()


def valid_totp(secret: str) -> bool:
    s = normalize_totp(secret)
    if len(s) < 16:
        return False
    try:
        base64.b32decode(s + "=" * (-len(s) % 8))
    except (binascii.Error, ValueError):
        return False
    return True


def set_credentials(password: str, totp: str | None = None) -> None:
    """设置页保存。password 为空 = 关闭登录并清掉 TOTP；totp 传 None = 沿用现有密钥。"""
    if not password:
        store.set_auth_config(None, None)
        invalidate_cache()
        store.audit("admin", "auth.disable", "admin", {})
        return
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"口令至少 {MIN_PASSWORD} 位")
    if totp is None:
        totp = (_creds() or {}).get("totp", "")
    totp = normalize_totp(totp)
    if totp and not valid_totp(totp):
        raise ValueError("TOTP 密钥不是合法的 base32")
    # 换凭据与清零防重放步号在同一事务里，避免新旧口令之间出现重放窗口
    store.set_auth_config(hash_password(password), totp or None, reset_totp_step=True)
    invalidate_cache()
    store.audit("admin", "auth.update", "admin", {"totp": bool(totp)})


def new_totp() -> dict[str, str]:
    secret = secret_hint()
    uri = (f"otpauth://totp/{LABEL}?secret={secret}"
           f"&issuer=ModularTerminal")
    return {"secret": secret, "uri": uri}


def config_state() -> dict[str, Any]:
    """设置页用：不返回任何密钥，只说现状。"""
    c, has_row = _load()
    return {
        "required": c is not None,
        "totp": bool(c and c["totp"]),
        "source": "none" if c is None else c["source"],
        "disabled": c is None and has_row,
    }


# ---------------------------------------------------------------- 会话

def _sign(payload: str) -> str:
    c = _creds() or {}
    key = (config.SESSION_KEY or c.get("hash") or c.get("plain") or "").encode()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()[:32]


def issue_session(now: int | None = None) -> str:
    body = json.dumps({"sub": "admin", "exp": (now or int(time.time())) + SESSION_TTL},
                      separators=(",", ":"))
    raw = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    return f"{raw}.{_sign(raw)}"


def check_session(token: str | None, now: int | None = None) -> bool:
    if not token or "." not in token:
        return False
    raw, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(sig, _sign(raw)):
        return False
    try:
        body = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    except (ValueError, TypeError):
        return False
    return body.get("sub") == "admin" and body.get("exp", 0) > (now or int(time.time()))


def check_password(password: str) -> bool:
    c = _creds()
    if c is None:
        return True
    if "hash" in c:
        return verify_hash(c["hash"], password)
    return hmac.compare_digest(password, c["plain"])


def login(password: str, code: str, ip: str = "") -> dict[str, Any]:
    c = _creds()
    if c is None:
        return {"ok": True, "token": issue_session()}
    wait = locked_for(ip)
    if wait:
        store.audit("anon", "auth.login", "admin",
                    {"result": "locked", "wait": wait, "ip": ip})
        return {"ok": False, "error": f"失败次数过多，{wait // 60 + 1} 分钟后再试", "wait": wait}

    def fail(reason: str, message: str) -> dict[str, Any]:
        _fails.setdefault(ip or "-", []).append(time.time())
        store.audit("anon", "auth.login", "admin",
                    {"result": reason, "ip": ip, "window": FAIL_WINDOW})
        return {"ok": False, "error": message}

    if not check_password(password):
        return fail("bad_password", "口令不正确")
    if c["totp"]:
        step = totp_step(c["totp"], code)
        if step is None:
            return fail("bad_totp", "动态码不正确或已过期")
        # 同一时间步只成功一次：抓到一个码也无法在 30 秒窗口里重放
        if not store.claim_totp_step(step):
            return fail("totp_replay", "动态码已用过，等下一个再登录")
    _fails.pop(ip or "-", None)
    store.audit("admin", "auth.login", "admin", {"result": "ok", "ip": ip})
    return {"ok": True, "token": issue_session()}


def state(token: str | None) -> dict[str, Any]:
    c = _creds()
    return {
        "required": c is not None,
        "totp": bool(c and c["totp"]),
        "authed": c is None or check_session(token),
    }


def secret_hint() -> str:
    """生成一个 TOTP 密钥；首次部署和设置页的「生成」都用它。"""
    return base64.b32encode(os.urandom(10)).decode().rstrip("=")
