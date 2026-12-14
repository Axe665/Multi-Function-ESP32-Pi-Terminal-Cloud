"""云节点配置。单租户、单机，全部走环境变量。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 前端构建产物；生产由 Caddy 服务，单进程调试时挂这里
STATIC = Path(__file__).resolve().parent.parent / "web" / "dist"


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


DATA_DIR = Path(_env("CLOUD_DATA_DIR", str(ROOT / "data")))
BACKUP_DIR = Path(_env("CLOUD_BACKUP_DIR", str(ROOT / "backups")))
# 每周离线副本的对称加密口令文件（gpg --passphrase-file）
BACKUP_KEY_FILE = Path(_env("CLOUD_BACKUP_KEY_FILE", "")) if _env("CLOUD_BACKUP_KEY_FILE") else None

# 主库：Postgres 16（文档 §6.2 的 DDL 直接可用）
# 口令由 compose 的 CLOUD_DB_PASSWORD / CLOUD_REDIS_PASSWORD 提供；本机原生模式
# 连 127.0.0.1，没设就按无口令（Redis 口令留空时 URL 不带它）。
_DB_PASSWORD = _env("CLOUD_DB_PASSWORD", "cloud")
_REDIS_PASSWORD = _env("CLOUD_REDIS_PASSWORD")
PG_DSN = _env("CLOUD_PG_DSN",
              f"postgresql://cloud:{_DB_PASSWORD}@127.0.0.1:5432/cloud")
# 进程内连接池大小；api + worker 合计别超过 Postgres max_connections（默认 100）
DB_POOL_MIN = max(0, int(_env("CLOUD_DB_POOL_MIN", "1")))
DB_POOL_MAX = max(1, int(_env("CLOUD_DB_POOL_MAX", "12")))
DB_POOL_TIMEOUT = float(_env("CLOUD_DB_POOL_TIMEOUT", "5"))
# 单条语句上限；worker 的大清理/聚合万一超过可调大或设 0 关闭
DB_STATEMENT_TIMEOUT_MS = int(_env("CLOUD_DB_STATEMENT_TIMEOUT_MS", "60000"))
# 任务队列 + 缓存
REDIS_URL = _env("CLOUD_REDIS_URL",
                 f"redis://:{_REDIS_PASSWORD}@127.0.0.1:6379/0" if _REDIS_PASSWORD
                 else "redis://127.0.0.1:6379/0")
# 测试与无 Redis 的演示：任务同步执行，不进队列
QUEUE_SYNC = _env("CLOUD_QUEUE_SYNC", "0") == "1"

CLOUD_ID = _env("CLOUD_ID", "cloud-home-01")
CLOUD_NAME = _env("CLOUD_NAME", "私有云 · 家庭实验室")

# 边上报令牌；公网部署必须设置，见 README「安全边界」。
EDGE_TOKEN = _env("CLOUD_EDGE_TOKEN")
ADMIN_TOKEN = _env("CLOUD_ADMIN_TOKEN")

K_MIN = int(_env("CLOUD_K_MIN", "5"))
# L2 聚合保留 2 年；L3 文本（建议/词频/报告）保留 1 年（文档 §8.1）
RETENTION_DAYS = int(_env("CLOUD_RETENTION_DAYS", "730"))
TEXT_RETENTION_DAYS = int(_env("CLOUD_TEXT_RETENTION_DAYS", "365"))

# 演示模式：compose 里默认开，UI 会挂「演示模式」横幅（文档 §8.5）
DEMO = _env("CLOUD_DEMO", "0") != "0"
BUILD = _env("CLOUD_BUILD", "dev")
# 只给摄取口用：本机不用客户端证书/令牌调 /ingest 时显式打开。
# 管理接口不再看它——没配口令就是开放，由设置页负责上锁。
DEMO_OPEN = _env("CLOUD_DEMO_OPEN") == "1"

# mDNS 广播 _orpi-cloud._tcp（文档 §6.1 / §5.9）
MDNS_ENABLED = _env("CLOUD_MDNS", "1") != "0"
MDNS_PORT = int(_env("CLOUD_MDNS_PORT", "8443"))
CA_CERT = Path(_env("CLOUD_CA_CERT", "/certs/cloud-ca.crt"))

# 模式 B（默认）：本地 Ollama；模式 A：公有 API，默认关。
AI_MODE = _env("CLOUD_AI_MODE", "local")
# 模式 A 会把聚合发到公有 API，只能由部署方在配置里开；接口上的 mode 参数
# 默认改不动它（见 api.ai_generate）。
ALLOW_MODE_SWITCH = _env("CLOUD_ALLOW_MODE_SWITCH") == "1"
OLLAMA_URL = _env("CLOUD_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
# 文档 §6.1/§6.3 定的是 Qwen3.5-9B q4；compose 也默认 qwen3.5:9b，这里别再留裸名字
OLLAMA_MODEL = _env("CLOUD_OLLAMA_MODEL", "qwen3.5:9b")
# 可选：模型文件的 SHA256 清单值（ollama /api/tags 里的 digest），配了就自检
OLLAMA_SHA256 = _env("CLOUD_OLLAMA_SHA256")
# 没配上面的值时，把首次看到的模型 digest 记到这里（文档 §6.8）
MODEL_MANIFEST = Path(_env("CLOUD_MODEL_MANIFEST", str(DATA_DIR / "model_manifest.json")))
PUBLIC_API_KEY = _env("CLOUD_PUBLIC_API_KEY")
PUBLIC_API_URL = _env("CLOUD_PUBLIC_API_URL", "")
PUBLIC_MODEL = _env("CLOUD_PUBLIC_MODEL", "qwen3.5")
# 模式 A 的月度预算（token），超了就自动退回规则模板
API_BUDGET_TOKENS = int(_env("CLOUD_API_BUDGET_TOKENS", "200000"))

# 管理员登录：口令 + TOTP。都不设就是本机演示模式。
ADMIN_PASSWORD = _env("CLOUD_ADMIN_PASSWORD")
ADMIN_TOTP = _env("CLOUD_ADMIN_TOTP")
SESSION_KEY = _env("CLOUD_SESSION_KEY")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
