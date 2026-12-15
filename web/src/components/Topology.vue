<script setup>
/**
 * 全网拓扑：本机在中心，边围一圈，设备挂在各自边上。
 * 用响应式 SVG 而不是固定像素坐标的 ECharts graph：窄宽度不裁切，
 * 节点本身就能聚焦/回车下钻，读屏也有完整标签。
 */
import { computed } from 'vue'
import EmptyState from './EmptyState.vue'

const props = defineProps({
  edges: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  cloudName: { type: String, default: '' },
})
const emit = defineEmits(['pick'])

const CX = 400
const CY = 210
const MAX_EDGES = 10
const MAX_DEVICES_PER_EDGE = 8

const ago = (ms) => {
  if (!ms) return '没有上报'
  const mins = Math.max(0, Math.round((Date.now() - ms) / 60000))
  return mins < 60 ? `${mins} 分钟前上报` : `${Math.round(mins / 60)} 小时前上报`
}
const short = (s, n) => {
  const t = String(s || '')
  return t.length > n ? `${t.slice(0, n)}…` : t
}

// 节点过多时 SVG 会糊成一团：只画最活跃的边，每边最多几台设备，其余去列表看
const shownEdges = computed(() => [...(props.edges || [])]
  .sort((a, b) => (Number(b.online_devices || 0) - Number(a.online_devices || 0))
    || ((b.devices || 0) - (a.devices || 0))
    || String(a.edge_id).localeCompare(String(b.edge_id)))
  .slice(0, MAX_EDGES))
const shownDeviceCount = computed(() => {
  const shownIds = new Set(shownEdges.value.map((e) => e.edge_id))
  const counts = new Map()
  for (const d of props.devices || []) {
    if (shownIds.has(d.edge_id)) counts.set(d.edge_id, (counts.get(d.edge_id) || 0) + 1)
  }
  let total = 0
  for (const n of counts.values()) total += Math.min(n, MAX_DEVICES_PER_EDGE)
  return total
})
const limited = computed(() => shownEdges.value.length < (props.edges || []).length
  || shownDeviceCount.value < (props.devices || []).length)

const layout = computed(() => {
  const edges = shownEdges.value
  const byEdge = new Map(edges.map((e) => [e.edge_id, []]))
  for (const d of props.devices || []) {
    if (!byEdge.has(d.edge_id)) byEdge.set(d.edge_id, [])
    byEdge.get(d.edge_id).push(d)
  }

  const n = Math.max(1, edges.length)
  const rx = edges.length > 4 ? 270 : 250
  const ry = edges.length > 4 ? 130 : 118
  // 两个边横排更省高度；一个边放右侧，三个以上从正上方开始围一圈
  const start = edges.length <= 2 ? 0 : -Math.PI / 2
  const links = []
  const edgeNodes = []
  const deviceNodes = []

  edges.forEach((e, i) => {
    const ang = (i / n) * Math.PI * 2 + start
    const ux = Math.cos(ang)
    const uy = Math.sin(ang)
    const x = CX + ux * rx
    const y = CY + uy * ry
    const online = e.online_devices > 0
    const name = e.name || e.edge_id
    const anchor = ux > 0.35 ? 'start' : ux < -0.35 ? 'end' : 'middle'

    edgeNodes.push({
      id: `edge:${e.edge_id}`,
      data: e,
      x,
      y,
      online,
      online_devices: e.online_devices ?? 0,
      devices: e.devices ?? 0,
      lx: x + ux * 36,
      ly: y + uy * 36 + 4,
      anchor,
      label: short(name, 12),
      title: `${name}（${e.edge_id}）\n${e.online_devices ?? 0} / ${e.devices ?? 0} 台在线，${ago(e.last_seen)}`,
      aria: `边 ${name}，${e.online_devices ?? 0}/${e.devices ?? 0} 台设备在线，${ago(e.last_seen)}；按回车查看边与设备`,
    })
    links.push({
      id: `cloud-${e.edge_id}`,
      x1: CX, y1: CY, x2: x, y2: y, offline: !online,
    })

    const kids = (byEdge.get(e.edge_id) || []).slice(0, MAX_DEVICES_PER_EDGE)
    const perRow = 5
    const tx = -uy
    const ty = ux
    kids.forEach((d, j) => {
      const row = Math.floor(j / perRow)
      const col = j % perRow
      const rowCount = Math.min(perRow, kids.length - row * perRow)
      const inward = 58 + row * 28
      const offset = (col - (rowCount - 1) / 2) * 22
      const dx = x - ux * inward + tx * offset
      const dy = y - uy * inward + ty * offset
      deviceNodes.push({
        id: `device:${d.device_id}`,
        data: d,
        x: dx,
        y: dy,
        online: Boolean(d.online),
        label: short(d.device_id, 14),
        title: `${d.device_id}\n${d.edge_id} · ${d.online ? '在线' : '离线'}`,
        aria: `设备 ${d.device_id}，位于边 ${d.edge_id}，${d.online ? '在线' : '离线'}；按回车查看设备详情`,
      })
      links.push({
        id: `link-${e.edge_id}-${d.device_id}`,
        x1: x, y1: y, x2: dx, y2: dy, offline: !d.online,
      })
    })
  })
  return { links, edges: edgeNodes, devices: deviceNodes }
})

const pickEdge = (e) => emit('pick', 'edge', e)
const pickDevice = (d) => emit('pick', 'device', d)
</script>

<template>
  <div class="topo">
    <EmptyState
      v-if="!edges.length"
      compact
      title="还没有边接入"
      hint="边完成第一次上报后会出现在拓扑里。"
    />
    <template v-else>
      <svg
        class="topo-svg"
        viewBox="0 0 800 420"
        role="group"
        aria-label="全网拓扑：私有云、边与设备"
      >
        <line
          v-for="l in layout.links"
          :key="l.id"
          class="topo-link"
          :class="{ 'is-offline': l.offline }"
          :x1="l.x1"
          :y1="l.y1"
          :x2="l.x2"
          :y2="l.y2"
        />

        <g class="topo-node topo-cloud">
          <title>{{ cloudName || '本机' }} · 私有云 · 单租户</title>
          <circle class="node-shape" :cx="CX" :cy="CY" r="28" />
          <text class="cloud-icon" :x="CX" :y="CY + 5" text-anchor="middle">云</text>
          <text class="node-label" :x="CX" :y="CY + 52" text-anchor="middle">{{ short(cloudName || '本机', 10) }}</text>
        </g>

        <g
          v-for="e in layout.edges"
          :key="e.id"
          class="topo-node edge-node"
          :class="{ 'is-offline': !e.online }"
          tabindex="0"
          role="button"
          :aria-label="e.aria"
          @click="pickEdge(e.data)"
          @keydown.enter.prevent="pickEdge(e.data)"
          @keydown.space.prevent="pickEdge(e.data)"
        >
          <title>{{ e.title }}</title>
          <circle class="node-ring" :cx="e.x" :cy="e.y" r="34" />
          <circle class="node-shape" :cx="e.x" :cy="e.y" r="26" />
          <text class="edge-count" :x="e.x" :y="e.y + 5" text-anchor="middle">{{ e.online_devices }}/{{ e.devices }}</text>
          <text class="node-label" :x="e.lx" :y="e.ly" :text-anchor="e.anchor">{{ e.label }}</text>
        </g>

        <g
          v-for="d in layout.devices"
          :key="d.id"
          class="topo-node device-node"
          :class="{ 'is-offline': !d.online }"
          tabindex="0"
          role="button"
          :aria-label="d.aria"
          @click="pickDevice(d.data)"
          @keydown.enter.prevent="pickDevice(d.data)"
          @keydown.space.prevent="pickDevice(d.data)"
        >
          <title>{{ d.title }}</title>
          <circle class="node-ring" :cx="d.x" :cy="d.y" r="15" />
          <circle class="node-hit" :cx="d.x" :cy="d.y" r="16" />
          <circle class="node-shape" :cx="d.x" :cy="d.y" r="8" />
          <text class="device-label" :x="d.x" :y="d.y + 25" text-anchor="middle">{{ d.label }}</text>
        </g>
      </svg>

      <div class="topo-legend">
        <span class="lg"><i class="swatch swatch--cloud"></i>私有云</span>
        <span class="lg"><i class="swatch swatch--edge"></i>边在线</span>
        <span class="lg"><i class="swatch swatch--offline"></i>边离线</span>
        <span class="lg"><i class="swatch swatch--device"></i>设备在线</span>
        <span class="lg"><i class="swatch swatch--offline"></i>设备离线</span>
      </div>
      <p v-if="limited" class="topo-note md-muted small">
        共 {{ edges.length }} 个边、{{ devices.length }} 台设备；拓扑最多展示 {{ MAX_EDGES }} 个边、每边 {{ MAX_DEVICES_PER_EDGE }} 台设备，其余请在「边与设备」查看。
      </p>
    </template>
  </div>
</template>

<style scoped>
.topo {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-height: 0;
}
.topo-svg {
  display: block;
  width: 100%;
  height: auto;
  max-height: 460px;
  overflow: visible;
}
.topo-link {
  stroke: var(--md-outline-variant);
  stroke-width: 1.5;
  transition: stroke var(--md-dur-short) var(--md-ease);
}
.topo-link.is-offline {
  stroke-dasharray: 5 4;
  opacity: 0.7;
}

.topo-node {
  cursor: pointer;
}
.topo-node:focus-visible {
  outline: none;
}
.topo-cloud {
  cursor: default;
}
.node-ring {
  fill: none;
  stroke: transparent;
  stroke-width: 3;
}
.topo-node:focus-visible .node-ring {
  stroke: var(--md-primary);
}
.node-hit {
  fill: var(--md-scrim);
  fill-opacity: 0;
  pointer-events: all;
}
.node-shape {
  stroke: var(--md-card-bg);
  stroke-width: 2;
  transition: stroke var(--md-dur-short) var(--md-ease),
    stroke-width var(--md-dur-short) var(--md-ease);
}
.topo-node:hover .node-shape {
  stroke-width: 3;
}
.topo-cloud .node-shape {
  fill: var(--md-primary-container);
  stroke: var(--md-primary);
}
.cloud-icon {
  fill: var(--md-on-primary-container);
  font: var(--md-label-large);
  pointer-events: none;
}
.node-label {
  fill: var(--md-on-surface);
  font-size: 13px;
  font-weight: 500;
  paint-order: stroke;
  stroke: var(--md-card-bg);
  stroke-width: 4px;
  stroke-linejoin: round;
  pointer-events: none;
  user-select: none;
}
.edge-node .node-shape {
  fill: var(--md-primary);
}
.edge-node.is-offline .node-shape {
  fill: var(--md-surface-container-highest);
  stroke: var(--md-outline);
  stroke-dasharray: 5 3;
}
.edge-node.is-offline .node-label {
  fill: var(--md-on-surface-variant);
}
.edge-count {
  fill: var(--md-on-primary);
  font-size: 12px;
  font-weight: 500;
  pointer-events: none;
  user-select: none;
}
.edge-node.is-offline .edge-count {
  fill: var(--md-on-surface-variant);
}
.device-node .node-shape {
  fill: var(--md-tertiary);
}
.device-node.is-offline .node-shape {
  fill: var(--md-surface-container-highest);
  stroke: var(--md-outline);
  stroke-width: 2;
}
.device-label {
  fill: var(--md-on-surface);
  font-size: 11px;
  paint-order: stroke;
  stroke: var(--md-card-bg);
  stroke-width: 3px;
  stroke-linejoin: round;
  pointer-events: none;
  user-select: none;
  opacity: 0;
  transition: opacity var(--md-dur-short) var(--md-ease);
}
.device-node:hover .device-label,
.device-node:focus-visible .device-label {
  opacity: 1;
}

.topo-note {
  margin: 0;
}
.topo-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-4);
  font: var(--md-label-medium);
  color: var(--md-on-surface-variant);
}
.lg {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.swatch {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  flex: none;
}
.swatch--cloud {
  background: var(--md-primary-container);
  border: 2px solid var(--md-primary);
}
.swatch--edge {
  background: var(--md-primary);
}
.swatch--device {
  background: var(--md-tertiary);
}
.swatch--offline {
  background: var(--md-surface-container-highest);
  border: 2px solid var(--md-outline);
}
</style>
