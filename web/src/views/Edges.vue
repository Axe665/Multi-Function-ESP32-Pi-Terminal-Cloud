<script setup>
import { computed, onMounted, ref } from 'vue'
import { api, fmtTime } from '../api'
import PageLead from '../components/PageLead.vue'
import Icon from '../components/Icon.vue'
import EmptyState from '../components/EmptyState.vue'
import MdTextField from '../components/md/MdTextField.vue'

const edges = ref([])
const devices = ref([])
const activeEdge = ref('')
const query = ref('')
const error = ref('')

// 文档 §6.4 的两级下钻：先点边，再看这台边下面的设备
const shown = computed(() => {
  const q = query.value.trim().toLowerCase()
  return devices.value.filter((d) => {
    if (activeEdge.value && d.edge_id !== activeEdge.value) return false
    if (!q) return true
    return [d.device_id, d.scene, nameOf(d.edge_id)]
      .some((s) => String(s || '').toLowerCase().includes(q))
  })
})

const lastSeen = computed(() => {
  if (!devices.value.length) return '—'
  const max = Math.max(...devices.value.map((d) => d.last_seen || 0))
  return max ? fmtTime(max) : '—'
})

const onlinePct = (e) => (e.devices ? Math.round((e.online_devices / e.devices) * 100) : 0)

onMounted(async () => {
  try {
    ;[edges.value, devices.value] = await Promise.all([api('/edges'), api('/devices')])
  } catch (e) {
    error.value = e.message
  }
})

const nameOf = (id) => edges.value.find((e) => e.edge_id === id)?.name || id
const toggleEdge = (id) => { activeEdge.value = activeEdge.value === id ? '' : id }
</script>

<template>
  <Teleport to="#appbar-actions">
    <MdTextField v-model="query" label="搜索设备" placeholder="设备 ID、场景或边" style="width: 220px" />
    <md-text-button v-if="activeEdge" type="button" @click="activeEdge = ''">显示全部边</md-text-button>
  </Teleport>

  <p v-if="error" class="error">{{ error }}</p>

  <PageLead :sub="`${edges.length} 个边，${devices.length} 台设备。选择边可筛选设备，选择设备查看趋势。`" />

  <div class="md-grid">
    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>边对比</h2>
        <span class="meta">在线 = 最近 2 小时内上报；有数据 = 近 7 天每日聚合</span>
      </div>
      <div v-if="edges.length" class="cmp-grid">
        <button
          v-for="e in edges"
          :key="e.edge_id"
          type="button"
          class="cmp-tile"
          :class="{ 'cmp-tile--active': activeEdge === e.edge_id }"
          :aria-pressed="activeEdge === e.edge_id"
          :aria-label="`${e.name}：${onlinePct(e)}% 设备在线，${e.days}/7 天有数据，按回车筛选设备`"
          @click="toggleEdge(e.edge_id)"
        >
          <span class="cmp-top">
            <span class="cmp-name">{{ e.name }}</span>
            <Icon
              v-if="activeEdge === e.edge_id"
              name="check_circle"
              :filled="true"
              :size="20"
            />
          </span>
          <span class="cmp-pct">{{ onlinePct(e) }}%</span>
          <span class="cmp-meta">{{ e.online_devices }} / {{ e.devices }} 台在线</span>
          <span
            class="cmp-bar"
            role="progressbar"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-valuenow="onlinePct(e)"
            :aria-label="`${e.name} 在线设备比例`"
          >
            <span class="cmp-bar-fill" :style="{ width: `${onlinePct(e)}%` }"></span>
          </span>
          <span class="cmp-foot">
            <span>{{ e.days }}/7 天有数据</span>
            <span class="md-chip" :class="e.group_analysis === false ? 'md-chip--warn' : 'md-chip--idle'">
              {{ e.group_analysis === false ? '仅计数' : '群体分析' }}
            </span>
          </span>
        </button>
      </div>
      <EmptyState v-else compact title="还没有边接入" hint="边完成第一次上报后会出现在这里。" />
    </section>

    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>边节点</h2>
        <span class="meta">点一行筛选下方设备</span>
      </div>
      <div v-if="edges.length" class="md-list">
        <button
          v-for="e in edges"
          :key="e.edge_id"
          type="button"
          class="md-list-item edge-row"
          :class="{ 'edge-row--active': activeEdge === e.edge_id }"
          :aria-pressed="activeEdge === e.edge_id"
          @click="toggleEdge(e.edge_id)"
        >
          <span class="md-list-icon row-icon"><Icon name="hub" /></span>
          <div class="md-grow">
            <div class="md-list-title">{{ e.name }}</div>
            <div class="md-list-sub md-mono">{{ e.edge_id }}</div>
          </div>
          <div class="md-list-trail edge-trail">
            <span class="md-chip" :class="e.group_analysis === false ? 'md-chip--warn' : 'md-chip--idle'">
              {{ e.group_analysis === false ? '仅计数' : '群体分析' }}
            </span>
            <span class="stat">
              <b :class="{ 'is-zero': !e.online_devices }">{{ e.online_devices }}</b>
              <span>/ {{ e.devices }} 在线</span>
            </span>
            <span class="stat">
              <b :class="{ 'is-zero': !e.days }">{{ e.days }}</b>
              <span>/ 7 天有数据</span>
            </span>
            <span class="stat">
              <b :class="{ 'is-zero': !e.k_min }">{{ e.k_min }}</b>
              <span>最小 k</span>
            </span>
            <span class="stat">
              <b :class="{ 'is-zero': !e.metrics.length }">{{ e.metrics.length }}</b>
              <span>指标</span>
            </span>
            <Icon
              :name="activeEdge === e.edge_id ? 'check_circle' : 'chevron_right'"
              :filled="activeEdge === e.edge_id"
            />
          </div>
        </button>
      </div>
      <EmptyState v-else compact title="还没有边接入" hint="边完成第一次上报后会出现在这里。" />
    </section>

    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>设备</h2>
        <span class="meta">
          {{ activeEdge ? nameOf(activeEdge) + ' · ' : '' }}{{ shown.length }} 台
        </span>
      </div>
      <div v-if="shown.length" class="md-list">
        <RouterLink
          v-for="d in shown"
          :key="d.device_id"
          :to="`/devices/${d.device_id}`"
          class="md-list-item device-row"
        >
          <span class="md-list-icon row-icon"><Icon name="devices" /></span>
          <div class="md-grow">
            <div class="md-list-title md-mono">{{ d.device_id }}</div>
            <div class="md-list-sub">
              {{ nameOf(d.edge_id) }}<span v-if="d.group_analysis === false">（仅计数）</span>
              · {{ d.scene || '—' }}
            </div>
          </div>
          <div class="md-list-trail device-trail">
            <span class="stat">
              <b :class="{ 'is-zero': !d.days }">{{ d.days }}</b>
              <span>/ 7 天有数据</span>
            </span>
            <span class="stat">
              <b :class="{ 'is-zero': !d.k_min }">{{ d.k_min }}</b>
              <span>最小 k</span>
            </span>
            <span class="md-status" :class="d.online ? 'md-status--ok' : 'md-status--critical'">
              {{ d.online ? '在线' : '离线' }}
            </span>
            <Icon name="chevron_right" />
          </div>
        </RouterLink>
      </div>
      <EmptyState
        v-else
        compact
        :title="query.trim() ? '没有匹配的设备' : '这个边还没有设备上报'"
        :hint="query.trim() ? '换个关键词试试，或清空搜索框。' : '设备第一次上报后会出现在这里。'"
      />
      <p v-if="devices.length" class="md-muted small hint">最近一次上报 {{ lastSeen }}。</p>
      <p v-else class="md-muted small hint">还没有设备上报记录。</p>
    </section>
  </div>
</template>

<style scoped>
.error {
  color: var(--md-error);
  max-width: var(--content-max);
  margin: 0 auto var(--space-3);
}

.cmp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: var(--space-3);
}
.cmp-tile {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  min-height: 112px;
  padding: var(--space-4);
  border: 0;
  border-radius: var(--md-shape-md);
  background: var(--md-surface-container);
  color: var(--md-on-surface);
  text-align: left;
  cursor: pointer;
  transition: background-color var(--md-dur-short) var(--md-ease);
}
.cmp-tile:hover {
  background: var(--md-surface-container-high);
}
.cmp-tile--active {
  background: var(--md-secondary-container);
  color: var(--md-on-secondary-container);
}
.cmp-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.cmp-name {
  font: var(--md-title-small);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cmp-pct {
  font: var(--md-headline-medium);
  letter-spacing: -0.01em;
}
.cmp-meta {
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
}
.cmp-tile--active .cmp-meta {
  color: inherit;
  opacity: 0.78;
}
.cmp-bar {
  display: block;
  height: 6px;
  margin-top: var(--space-1);
  border-radius: var(--md-shape-full);
  background: var(--md-surface-container-highest);
  overflow: hidden;
}
.cmp-bar-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--md-primary);
}
.cmp-tile--active .cmp-bar {
  background: color-mix(in srgb, var(--md-on-secondary-container) 16%, transparent);
}
.cmp-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  margin-top: var(--space-1);
  font: var(--md-label-medium);
  color: var(--md-on-surface-variant);
}
.cmp-tile--active .cmp-foot {
  color: inherit;
}

.edge-row,
.device-row {
  width: 100%;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.edge-row:hover,
.device-row:hover {
  background: color-mix(in srgb, var(--md-on-surface) 6%, transparent);
}
.edge-row--active {
  background: var(--md-secondary-container);
  color: var(--md-on-secondary-container);
}
.edge-row--active:hover {
  background: color-mix(in srgb, var(--md-secondary-container) 92%, var(--md-on-secondary-container));
}
.edge-row .md-grow,
.device-row .md-grow {
  flex: 1 1 220px;
}
.edge-row--active .md-list-sub,
.edge-row--active .stat,
.edge-row--active .stat b {
  color: inherit;
}
.row-icon {
  border-radius: var(--md-shape-md) !important;
  flex: none;
}
.md-list-trail {
  flex-wrap: wrap;
  white-space: normal;
  justify-content: flex-end;
}
.stat {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  color: var(--md-on-surface-variant);
  font: var(--md-label-medium);
}
.stat b {
  font: var(--md-title-small);
  color: var(--md-on-surface);
}
.stat b.is-zero {
  font-weight: 400;
  color: var(--md-on-surface-variant);
}
.small { font: var(--md-body-small); }
.hint { margin-top: var(--space-3); }
</style>
