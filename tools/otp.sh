#!/usr/bin/env bash
# 打印当前管理员动态码（TOTP）与剩余秒数。
#   ./tools/otp.sh          打印一次
#   ./tools/otp.sh -w       每 5 秒刷新，输码时开着它
# 容器名可用 CLOUD_API_CONTAINER 覆盖（默认 mt-cloud-api）。
set -euo pipefail
cd "$(dirname "$0")/.."
API_CONTAINER="${CLOUD_API_CONTAINER:-mt-cloud-api}"
show() {
  docker exec "$API_CONTAINER" python -c "
from cloud import auth
import time
c = auth._creds() or {}
secret = c.get('totp') or ''
if not secret:
    raise SystemExit('当前没有启用的 TOTP（登录已关闭，或设置页里只配了口令）')
now = int(time.time())
print('动态码 %s   剩余 %2d 秒' % (auth.totp(secret, now), 30 - now % 30))
"
}
if [ "${1:-}" = "-w" ]; then
  while true; do clear; show; sleep 5; done
fi
show
