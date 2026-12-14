<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, fmtNum, fmtTime } from '../api'
import { chartTokens, useTheme } from '../lib/theme'
import StatusBar from '../components/StatusBar.vue'
import AlertList from '../components/AlertList.vue'
import ChartBox from '../components/ChartBox.vue'
import EmptyState from '../components/EmptyState.vue'
import Icon from '../components/Icon.vue'
import Topology from '../components/Topology.vue'

const o = ref(null)
const alerts = ref([])
const devices = ref([])
const counts = ref([])
const latest = ref(null)
const error = ref('')
let timer = 0
const router = useRouter()
const { theme } = useTheme()
const tk = computed(() => chartTokens(theme.value))

async function load() {
  try {
    const [over, al, dev, cnt] = await Promise.all([
      api('/overview'),
      api('/alerts').catch(() => []),
      api('/devices').catch(() => []),
      api('/daily/counts?days=7').catch(() => []),
    ])
    o.value = over
    alerts.value = al
    devices.value = dev
    counts.value = cnt
    latest.value = over.latest_ai
      ? await api(`/ai/reports/${over.latest_ai.id}`).catch(() => null)
      : null
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

onMounted(async () => {
  await load()
  timer = setInterval(load, 20000)
})
onBeforeUnmount(() => clearInterval(timer))

const status = computed(() => o.value?.status || { level: 'ok' })

const headline = computed(() => {
  const v = o.value
  if (!v) return '总览'
  const s = v.status
  if (s.level === 'critical') {
    return s.stale_edges && s.stale_edges === s.critical
      ? `${s.stale_edges} 个边掉线`
      : `${s.critical} 条严重异常待处理`
  }
  if (s.level === 'notice') return `${s.notice} 条异常待确认`
  const handled = (s.acked || 0) + (s.muted || 0)
  return `${v.edges_online}/${v.edges_total} 个边在线，${handled ? `${handled} 条已处理` : '没有待处理异常'}`
})

const sub = computed(() => {
  const v = o.value
  if (!v) return ''
  return `${v.edges_total} 个边、${v.devices_total} 台设备，只接收 k≥5 的日聚合；更新于 ${fmtTime(v.generated_at, true)}`
})

const pendingCount = computed(
  () => alerts.value.filter((a) => a.state === 'pending' || a.state === 'muted').length,
)

const dayLabel = (day, list) => {
  const i = list.indexOf(day)
  return i === list.length - 1 ? '今天' : `D-${list.length - 1 - i}`
}

// 1. 近 7 天完整率
const completeOption = computed(() => {
  const t = tk.value
  const days = o.value?.completeness_days || []
  const labels = days.map((_, i) => (i === days.length - 1 ? '今天' : `D-${days.length - 1 - i}`))
  return {
    grid: { left: 4, right: 8, top: 28, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis', valueFormatter: (v) => `${v}%` },
    xAxis: {
      type: 'category', data: labels,
      axisLabel: { fontSize: 12, color: t.axis },
      axisLine: { lineStyle: { color: t.split } }, axisTick: { show: false },
    },
    yAxis: {
      type: 'value', max: 100,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis, formatter: '{value}%' },
    },
    series: [{
      type: 'bar', data: days, barWidth: '58%',
      itemStyle: {
        color: (p) => (p.value < 80 ? t.notice : t.line),
        borderRadius: [3, 3, 0, 0],
      },
      label: {
        show: true, position: 'top', fontSize: 12, color: t.axis,
        formatter: (p) => `${p.value}%`,
      },
    }],
  }
})

// 2. 各边每日入库行数（堆叠）
const rowsOption = computed(() => {
  const t = tk.value
  const edges = o.value?.edges || []
  const days = [...new Set(counts.value.map((r) => r.day))].sort()
  const series = edges.map((e, i) => ({
    name: e.name || e.edge_id,
    type: 'bar',
    stack: 'rows',
    barWidth: '60%',
    itemStyle: { color: t.palette[i % t.palette.length] },
    data: days.map((d) => {
      const hit = counts.value.find((r) => r.day === d && r.edge_id === e.edge_id)
      return hit ? hit.n : 0
    }),
  }))
  return {
    grid: { left: 4, right: 8, top: 32, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: {
      top: 0, type: 'scroll', itemWidth: 10, itemHeight: 10,
      textStyle: { fontSize: 12, color: t.axis },
    },
    xAxis: {
      type: 'category', data: days.map((d) => dayLabel(d, days)),
      axisLabel: { fontSize: 12, color: t.axis },
      axisLine: { lineStyle: { color: t.split } }, axisTick: { show: false },
    },
    yAxis: {
      type: 'value', minInterval: 1, splitNumber: 3,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis },
    },
    series,
  }
})

// 3. 指标覆盖：每台设备在报几个指标
const coverRows = computed(() => (devices.value || []).slice(0, 8))
const coverOption = computed(() => {
  const t = tk.value
  const rows = coverRows.value
  return {
    grid: { left: 4, right: 40, top: 8, bottom: 4, containLabel: true },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const d = rows[p[0].dataIndex]
        return `${d.device_id}<br/>${(d.metrics || []).length} 个指标，最小 k ${d.k_min ?? '—'}`
      },
    },
    xAxis: {
      type: 'value', minInterval: 1,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis },
    },
    yAxis: {
      type: 'category', data: rows.map((d) => d.device_id), inverse: true,
      axisLabel: {
        fontSize: 12, color: t.text, width: 110, overflow: 'break', lineHeight: 15,
      },
      axisLine: { show: false }, axisTick: { show: false },
    },
    series: [{
      type: 'bar', barWidth: '58%',
      data: rows.map((d) => ({
        value: (d.metrics || []).length,
        itemStyle: { color: d.online ? t.line : t.axis, borderRadius: [0, 4, 4, 0] },
      })),
      label: { show: true, position: 'right', fontSize: 12, color: t.axis },
    }],
  }
})

// 4. 告警 Top 5（横条）
const alertsOption = computed(() => {
  const t = tk.value
  const top = (o.value?.alerts_top || []).slice(0, 5).reverse()
  const max = Math.max(1, ...top.map((a) => a.count))
  const step = Math.max(1, Math.ceil(max / 3))
  return {
    grid: { left: 4, right: 44, top: 6, bottom: 4, containLabel: true },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const a = top[p[0].dataIndex]
        return `${a.text}<br/>${a.edge}，${a.device}，${a.count} 次`
      },
    },
    xAxis: {
      type: 'value', max: step * 3, interval: step,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis },
    },
    yAxis: {
      type: 'category',
      data: top.map((a) => a.text),
      axisLabel: {
        fontSize: 12, color: t.text, width: 150, overflow: 'break', lineHeight: 15,
      },
      axisLine: { show: false }, axisTick: { show: false },
    },
    series: [{
      type: 'bar', data: top.map((a) => a.count), barWidth: '55%',
      itemStyle: { color: t.notice, borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', fontSize: 12, color: t.axis },
    }],
  }
})

// 5. 边在线率
const edgeOption = computed(() => {
  const t = tk.value
  const edges = o.value?.edges || []
  return {
    grid: { left: 4, right: 52, top: 6, bottom: 4, containLabel: true },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const e = edges[p[0].dataIndex]
        return `${e.name}<br/>${e.online_devices} / ${e.devices} 台在线`
      },
    },
    xAxis: {
      type: 'value', max: 100,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis, formatter: '{value}%' },
    },
    yAxis: {
      type: 'category', data: edges.map((e) => e.name),
      axisLabel: { fontSize: 12, color: t.text, width: 110, overflow: 'break', lineHeight: 15 },
      axisLine: { show: false }, axisTick: { show: false },
    },
    series: [{
      type: 'bar', barWidth: '55%',
      data: edges.map((e) => (e.devices ? Math.round((e.online_devices / e.devices) * 100) : 0)),
      itemStyle: {
        color: (p) => (p.value === 0 ? t.axis : t.line),
        borderRadius: [0, 3, 3, 0],
      },
      label: {
        show: true, position: 'right', fontSize: 12, color: t.axis,
        formatter: (p) => `${edges[p.dataIndex].online_devices}/${edges[p.dataIndex].devices}`,
      },
    }],
  }
})

function pickTopo(kind, d) {
  if (kind === 'device') router.push(`/devices/${d.device_id}`)
  else if (kind === 'edge') router.push('/edges')
}

function drillCover(p) {
  const d = coverRows.value[p.dataIndex]
  if (d) router.push(`/devices/${d.device_id}`)
}
</script>

<template>
  <Teleport to="#appbar-actions">
    <span v-if="o" class="md-chip">{{ o.ai_mode === 'api' ? '公有 API' : '本地模型' }}</span>
    <md-filled-button type="button" @click="router.push('/reports')">生成 AI 报告</md-filled-button>
  </Teleport>

  <p v-if="error" class="error">读不到总览：{{ error }}</p>

  <div class="md-grid">
    <StatusBar :status="status" :title="headline" :sub="sub" />

    <section v-if="o?.group_analysis_off?.length" class="md-card span-12 consent-note">
      <Icon name="warning" :size="20" />
      <span>
        <b>部分边只上报计数</b>
        <span class="consent-text">{{ o.group_analysis_off.join('、') }} 关掉了群体分析，下面的图不含这些边的分析数据。</span>
      </span>
    </section>

    <section class="md-card span-7">
      <div class="md-card-head">
        <h2>全网拓扑</h2>
        <span class="meta">点节点进详情；悬停或聚焦看设备名</span>
      </div>
      <Topology :edges="o?.edges || []" :devices="devices" :cloud-name="o?.cloud_name" @pick="pickTopo" />
    </section>

    <div class="span-5 top-stack">
      <section class="md-card">
        <div class="md-card-head">
          <h2>待处理</h2>
          <span class="meta">{{ o ? pendingCount : '—' }} 条</span>
        </div>
        <div v-if="o?.alerts?.length" class="sys-alerts">
          <div v-for="(a, i) in o.alerts" :key="i" class="sys-alert">
            <span class="md-status md-status--critical">系统</span>
            <span>{{ a.text }}</span>
          </div>
        </div>
        <AlertList :alerts="alerts" :limit="4" @changed="load" />
      </section>

      <section class="md-card">
        <div class="md-card-head">
          <h2>告警 Top 5</h2>
          <span class="meta">最近 7 天，点条看审计</span>
        </div>
        <ChartBox
          :option="alertsOption"
          height="220px"
          label="告警条数前五"
          :empty="!(o?.alerts_top || []).length"
          empty-text="没有告警"
          @click="router.push('/privacy')"
        />
      </section>
    </div>

    <section class="md-card span-4">
      <div class="md-card-head">
        <h2>边在线率</h2>
        <span class="meta">2 小时内上报</span>
      </div>
      <ChartBox
        :option="edgeOption"
        height="220px"
        label="各边在线设备比例"
        :empty="!(o?.edges || []).length"
        empty-text="还没有边接入"
        @click="router.push('/edges')"
      />
    </section>

    <section class="md-card span-4">
      <div class="md-card-head">
        <h2>近 7 天完整率</h2>
        <span class="meta">合计 {{ fmtNum(o?.completeness_7d, 1) }}%</span>
      </div>
      <ChartBox
        :option="completeOption"
        height="220px"
        label="近 7 天完整率"
        :empty="!(o?.completeness_days || []).length"
        empty-text="暂无完整率"
      />
    </section>

    <section class="md-card span-4">
      <div class="md-card-head">
        <h2>各边每日入库</h2>
        <span class="meta">行日聚合</span>
      </div>
      <ChartBox
        :option="rowsOption"
        height="220px"
        label="各边每日入库条数"
        :empty="!counts.length"
        empty-text="暂无入库记录"
        @click="router.push('/edges')"
      />
    </section>

    <section class="md-card span-6">
      <div class="md-card-head">
        <h2>指标覆盖</h2>
        <span class="meta">{{ devices.length > 8 ? '前 8 台在报指标数' : '每台在报指标数' }}</span>
      </div>
      <ChartBox
        :option="coverOption"
        height="220px"
        :on-click="drillCover"
        label="各设备上报的指标数"
        :empty="!devices.length"
        empty-text="还没有设备"
      />
    </section>

    <section class="md-card span-6 report-brief">
      <div class="md-card-head">
        <h2>本周报告摘要</h2>
        <span class="head-right">
          <span v-if="latest" class="md-chip">
            {{ latest.content?.confidence === 'high' ? '高置信' : '规则模板' }}
          </span>
          <md-text-button type="button" @click="router.push('/reports')">查看报告</md-text-button>
        </span>
      </div>
      <article v-if="latest" class="brief">
        <h3>{{ latest.content.headline }}</h3>
        <p class="md-muted small">{{ latest.period_start }} – {{ latest.period_end }}，{{ latest.model }}</p>
        <p class="narrative">{{ latest.content.narrative }}</p>
      </article>
      <EmptyState v-else compact title="还没有报告" hint="生成一份周报后，摘要会出现在这里。" />
    </section>
  </div>
</template>

<style scoped>
.error {
  color: var(--md-error);
  max-width: var(--content-max);
  margin: 0 auto var(--space-3);
}
.consent-note {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  background: var(--md-notice-container);
  color: var(--md-on-notice-container);
}
.top-stack {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  min-width: 0;
}
.consent-text {
  margin-left: var(--space-2);
  color: inherit;
  opacity: 0.88;
}
.sys-alerts {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
}
.sys-alert {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font: var(--md-body-medium);
  color: var(--md-on-surface);
}
.brief h3 {
  font: var(--md-title-medium);
  margin-bottom: 2px;
}
.head-right {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
}
.narrative {
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
  margin: var(--space-2) 0 0;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.small { font: var(--md-body-small); }
</style>
