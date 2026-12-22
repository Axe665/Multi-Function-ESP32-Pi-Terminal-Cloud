#!/usr/bin/env bash
# 验收脚本：跑在 compose 栈起来之后。
# 检查七个服务、队列有没有 worker、AI 报告能不能从队列里出来、备份能不能做。
#
# 本机默认带管理登录（CLOUD_ADMIN_PASSWORD + CLOUD_ADMIN_TOTP），所以管理接口
# 未登录时是 401 而不是 200；脚本会先用 docker/.env 里的口令换一个会话 cookie。
# 443 绑的是 CLOUD_BIND_ADDR（默认 CLOUD_LAN_IP），默认从 .env 取，也可以用 CLOUD_URL 覆盖。
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
if [ -f docker/.env ]; then set -a; . docker/.env; set +a; fi
BASE="${CLOUD_URL:-https://${CLOUD_LAN_IP:-localhost}}"
# 在 docker/ 目录执行 compose，自动读取 docker/.env 与 COMPOSE_FILE（可包含 compose.amd.yml）
compose() { (cd "$ROOT/docker" && docker compose "$@"); }

fail=0
ok()  { printf '  [OK]   %s\n' "$1"; }
bad() { printf '  [FAIL] %s\n' "$1"; fail=1; }
code() { curl -sk -o /dev/null -w '%{http_code}' -m 10 "$@"; }

echo "== 服务状态 =="
for s in caddy web api worker postgres redis; do
  state="$(compose ps --format '{{.Service}} {{.State}}' 2>/dev/null | awk -v s="$s" '$1==s{print $2}')"
  [ "$state" = "running" ] && ok "$s running" || bad "$s ${state:-未启动}"
done
# postgres 必须 healthy，否则 api 起来也会报错
pg_health="$(compose ps --format '{{.Service}} {{.Health}}' 2>/dev/null | awk '$1=="postgres"{print $2}')"
[ "$pg_health" = "healthy" ] && ok "postgres healthy" || bad "postgres ${pg_health:-no health}"

echo "== 接口 =="
[ "$(code "$BASE/api/v1/health")" = "200" ] \
  && ok "health" || bad "health 不通"

curl -sk -m 10 "$BASE/api/v1/health" > /tmp/mt-health.json
python3 - <<'PY' && ok "主库是 Postgres 且可用" || bad "主库不可用"
import json, sys
h = json.load(open("/tmp/mt-health.json"))
sys.exit(0 if h.get("db") == "ok" else 1)
PY

# 队列有没有 worker：health 故意不回队列拓扑（扫描者拿不到内网线索），
# 所以在 worker 容器里问一次 redis。
compose exec -T worker python -c \
  'from cloud import queue; s=queue.stats(); print(s); raise SystemExit(0 if s.get("workers", 0) >= 1 else 1)' \
  </dev/null 2>/dev/null | grep -q "'workers': [1-9]" \
  && ok "队列有 worker" || bad "队列没有 worker"

# 未登录的 401 是正确的（管理接口默认拒绝），能证明 api 和 Caddy 都通
c=$(code "$BASE/api/v1/overview")
case "$c" in
  200) ok "overview（已登录或演示开放）" ;;
  401) ok "overview 被登录挡住（401，符合管理接口默认拒绝）" ;;
  *)   bad "overview 不通：$c" ;;
esac

echo "== AI 报告（走队列） =="
COOKIE=$(mktemp)
trap 'rm -f "$COOKIE"' EXIT
if [ -n "${CLOUD_ADMIN_PASSWORD:-}" ]; then
  # 生效的凭据可能来自 .env（首次）或设置页存库（auth_config），统一走 auth._creds()
  CODE=$(compose exec -T api python -c \
    'from cloud import auth; c=auth._creds() or {}; print(auth.totp(c.get("totp") or "") if c.get("totp") else "")' \
    </dev/null 2>/dev/null | tr -d '\r\n ')
  curl -sk -c "$COOKIE" -m 15 -X POST -H 'content-type: application/json' \
    -d "{\"password\":\"$CLOUD_ADMIN_PASSWORD\",\"code\":\"$CODE\"}" \
    "$BASE/api/v1/auth/login" > /dev/null
fi
report="$(curl -sk -b "$COOKIE" -m 180 -X POST -H 'content-type: application/json' \
  -d '{"scope":"fleet","task":"weekly_narrative","mode":"rules"}' \
  "$BASE/api/v1/ai/reports")"
printf '%s' "$report" | grep -q '"headline"' \
  && ok "报告生成成功" || bad "报告生成失败：${report:0:120}"

echo "== 备份 =="
compose exec -T worker python -c \
  'from cloud import jobs; print(jobs.run_backup())' </dev/null 2>/dev/null | grep -q "'ok': True" \
  && ok "pg_dump 备份成功" || bad "备份失败"

echo "== 恢复演练 =="
compose exec -T worker python -c \
  'from cloud import jobs; print(jobs.run_restore_drill())' </dev/null 2>/dev/null | grep -q "'ok': True" \
  && ok "最新备份能恢复到临时库且行数对得上" || bad "恢复演练失败"

echo
[ "$fail" = "0" ] && echo "VERIFY: 全部通过" || { echo "VERIFY: 有失败项"; exit 1; }
