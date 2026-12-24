#!/usr/bin/env bash
# 只有 root 能做的三件事一次做完：
#   1) 防火墙（ufw 真启用时才动）
#   2) 宿主 Avahi 发布 _orpi-cloud._tcp（容器广播的是容器 IP，边发现不到）
#   3) cloud-ca 进系统受信根（浏览器仍要各自导入，Chrome/Edge 有独立存储）
#
# 用法：sudo bash scripts/host-setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD

if [ "$(id -u)" != "0" ]; then
  echo "需要 root：sudo bash scripts/host-setup.sh" >&2
  exit 1
fi

echo "== 1/3 防火墙 =="
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  for p in 443 8443 80; do ufw allow "$p/tcp" >/dev/null; done
  echo "  ufw 已放行 443、8443、80"
else
  echo "  ufw 未启用（ufw.conf ENABLED=no 或命令缺失），不需要放行规则"
fi

echo "== 2/3 mDNS 广播 =="
SVC=$ROOT/.run/orpi-cloud.service
if [ -f "$SVC" ]; then
  install -m 644 "$SVC" /etc/avahi/services/orpi-cloud.service
else
  # 没生成过就按 .env 现场算一份（install_avahi.sh 自己会 sudo tee）
  CLOUD_ID=$(sed -n 's/^CLOUD_ID=//p' "$ROOT/docker/.env" 2>/dev/null | tr -d '"' | head -1)
  CLOUD_ID=${CLOUD_ID:-cloud-home-01} bash "$ROOT/scripts/install_avahi.sh"
fi
systemctl restart avahi-daemon 2>/dev/null || true
if systemctl is-active --quiet avahi-daemon; then
  echo "  已发布 _orpi-cloud._tcp（avahi-daemon 正常）"
else
  echo "  avahi-daemon 没起来，看：journalctl -u avahi-daemon -n 30" >&2
fi

echo "== 3/3 系统受信根 =="
CA=$ROOT/docker/certs/cloud-ca.crt
if [ -f "$CA" ]; then
  install -m 644 "$CA" /usr/local/share/ca-certificates/mt-cloud-ca.crt
  update-ca-certificates >/dev/null 2>&1
  echo "  cloud-ca 已加入系统受信根（curl 不再需要 --cacert）"
  echo "  浏览器（Chrome/Edge/Firefox）仍需在各自己的证书设置里导入同一份 cloud-ca.crt"
else
  echo "  缺少 $CA，先跑 python3 scripts/make_certs.py" >&2
fi

echo
echo "完成。验证："
echo "  avahi-browse -rt _orpi-cloud._tcp"
LAN=$(sed -n 's/^CLOUD_LAN_IP=//p' "$ROOT/docker/.env" 2>/dev/null | tr -d '"' | head -1)
echo "  curl -s https://${LAN:-<内网IP>}/api/v1/health | head -c 120"
