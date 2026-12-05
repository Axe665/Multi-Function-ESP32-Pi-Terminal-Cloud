#!/usr/bin/env bash
# 删掉云端种子写入的演示边与相关行；真实边不受影响。
# 通过 compose 里的 postgres 容器执行，不碰宿主上的 psql。
set -euo pipefail
cd "$(dirname "$0")/.."

COMPOSE="docker/compose.yml"
if [ "${1:-}" != "--yes" ]; then
  echo "将删除 edges.is_demo=TRUE 的边，以及它们的 devices/telemetry/advice/reports。"
  read -r -p "确认输入 yes：" ans
  [ "$ans" = "yes" ] || { echo "已取消。"; exit 1; }
fi

docker compose -f "$COMPOSE" exec -T postgres psql -U cloud -d cloud <<'SQL'
BEGIN;
CREATE TEMP TABLE demo_edges AS SELECT edge_id FROM edges WHERE is_demo;
DELETE FROM telemetry_daily WHERE edge_id IN (SELECT edge_id FROM demo_edges);
DELETE FROM advice WHERE edge_id IN (SELECT edge_id FROM demo_edges);
DELETE FROM reports WHERE edge_id IN (SELECT edge_id FROM demo_edges);
DELETE FROM devices WHERE edge_id IN (SELECT edge_id FROM demo_edges);
DELETE FROM edges WHERE edge_id IN (SELECT edge_id FROM demo_edges);
COMMIT;
SQL

echo "已删除演示边。要重新生成：CLOUD_DEMO=1 CLOUD_AUTOSEED=1 ./run.sh"
