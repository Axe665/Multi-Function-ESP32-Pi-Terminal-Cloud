<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api, fmtNum, fmtDay } from '../api'
import PageLead from '../components/PageLead.vue'
import ChartBox from '../components/ChartBox.vue'
import EmptyState from '../components/EmptyState.vue'
import MdSelect from '../components/md/MdSelect.vue'
import { chartTokens, useTheme } from '../lib/theme'

const meta = ref({ metrics: [] })
const metric = ref('')
const scope = ref('edges')
const data = ref(null)
const error = ref('')
const { theme } = useTheme()
const tk = computed(() => chartTokens(theme.value))

async function loadMeta() {
  meta.value = await api('/meta')
  metric.value = meta.value.metrics[0]?.key || ''
}

async function loadCompare() {
  if (!metric.value) return
  data.value = await api(`/compare?metric=${encodeURIComponent(metric.value)}&scope=${scope.value}`)
}

onMounted(async () => {
  try {
    await loadMeta()
    await loadCompare()
  } catch (e) {
    error.value = e.message
  }
})
watch([metric, scope], loadCompare)

const metricOptions = computed(() =>
  meta.value.metrics.map((m) => ({
    value: m.key,
    label: m.unit ? `${m.label}（${m.unit}）` : m.label,
  })),
)
const scopeOptions = [
  { value: 'edges', label: '按边' },
  { value: 'devices', label: '按设备' },
]

const metricInfo = computed(() => meta.value.metrics.find((m) => m.key === metric.value))
const unit = computed(() => metricInfo.value?.unit || '')
const series = computed(() => data.value?.edges || data.value?.devices || [])
const days = computed(() => data.value?.days || [])
const lastDay = computed(() => days.value[days.value.length - 1] || '')

const pointOf = (s, day) => (s.points || []).find((p) => p.day === day)

const option = computed(() => {
  const t = tk.value
  const ss = series.value
  const dayList = days.value
  return {
    color: t.palette,
    grid: { left: 8, right: 20, top: 36, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'axis',
      formatter: (ps) => {
        if (!ps?.length) return ''
        const head = fmtDay(ps[0].axisValue)
        const lines = ps.map((p) => {
          const s = ss[p.seriesIndex]
          const raw = s ? pointOf(s, p.axisValue)?.value : null
          const val = p.value == null ? '—' : fmtNum(p.value, 1)
          const rawText = raw != null ? `（原始 ${fmtNum(raw, 2)} ${unit.value}）` : ''
          return `${p.marker}${p.seriesName}：指数 ${val}${rawText}`
        })
        return [head, ...lines].join('<br/>')
      },
    },
    legend: {
      top: 0, type: 'scroll', icon: 'roundRect', itemWidth: 10, itemHeight: 10,
      textStyle: { fontSize: 12, color: t.axis },
    },
    xAxis: {
      type: 'category',
      data: dayList,
      axisLabel: { formatter: (v) => fmtDay(v), fontSize: 12, color: t.axis },
      axisLine: { lineStyle: { color: t.split } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis, formatter: '{value}' },
    },
    series: ss.map((e, i) => ({
      name: e.name,
      type: 'line',
      smooth: true,
      symbol: 'circle',
      showSymbol: false,
      symbolSize: 5,
      lineStyle: { width: 2 },
      itemStyle: { color: t.palette[i % t.palette.length] },
      data: dayList.map((d) => pointOf(e, d)?.index ?? null),
      // 首日 100 是这页唯一的比较基准，画出来省得用户自己找
      ...(i === 0 ? {
        markLine: {
          silent: true, symbol: 'none',
          lineStyle: { color: t.axis, type: 'dashed', width: 1 },
          label: {
            formatter: '首日 = 100', color: t.axis, fontSize: 12, position: 'insideEndTop',
          },
          data: [{ yAxis: 100 }],
        },
      } : {}),
    })),
  }
})

const rows = computed(() => {
  const finalDay = lastDay.value
  return series.value.map((e) => {
    const points = e.points || []
    const first = points[0] || null
    const last = points[points.length - 1] || null
    const lastIndex = typeof last?.index === 'number' ? last.index : null
    const change = lastIndex === null ? null : lastIndex - 100
    return {
      ...e,
      first,
      last,
      lastIndex,
      change,
      count: points.length,
      missingLast: Boolean(last && finalDay && last.day !== finalDay),
    }
  })
})
</script>

<template>
  <Teleport to="#appbar-actions">
    <MdSelect v-model="metric" label="指标" :options="metricOptions" style="width: 240px" />
    <MdSelect v-model="scope" label="范围" :options="scopeOptions" style="width: 140px" />
  </Teleport>

  <p v-if="error" class="error">{{ error }}</p>

  <PageLead
    :sub="`图表以${scope === 'edges' ? '各边' : '各设备'}首个有值日归一到 100；表格另列原始均值，缺最后一天会标明。`"
  />

  <div class="md-grid">
    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>{{ scope === 'edges' ? '跨边走势' : '跨设备走势' }}</h2>
        <span class="meta">{{ metricInfo?.label || data?.metric }}，{{ days.length }} 天</span>
      </div>
      <ChartBox
        :option="option"
        height="320px"
        label="归一化后的走势对比"
        :empty="!series.length"
        empty-text="暂无可对比的数据"
        empty-hint="先接入边与设备，等第一批日聚合到达。"
      />
    </section>

    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>首末对比</h2>
        <span class="meta">较首日 = 末日指数 − 100（首日 = 100）；末日取各条线最后一个有值日</span>
      </div>
      <div v-if="rows.length" class="md-table-wrap">
        <table class="md-table">
          <thead>
            <tr>
              <th scope="col">{{ scope === 'edges' ? '边' : '设备' }}</th>
              <th scope="col" class="num">首日均值</th>
              <th scope="col" class="num">末日值</th>
              <th scope="col" class="num">较首日</th>
              <th scope="col" class="num">覆盖天数</th>
              <th scope="col" class="num">最小 k</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.device_id || r.edge_id">
              <td>
                <div class="name">{{ r.name }}</div>
                <div class="md-mono md-muted sub">{{ r.edge_id || r.device_id }}</div>
              </td>
              <td class="num">
                <div>{{ r.first ? fmtNum(r.first.value, 2) : '—' }}</div>
                <div v-if="r.first" class="md-muted small">{{ fmtDay(r.first.day) }}</div>
              </td>
              <td class="num">
                <div>{{ r.last ? fmtNum(r.last.value, 2) : '—' }}</div>
                <div v-if="r.last" class="md-muted small">
                  {{ fmtDay(r.last.day) }}<template v-if="r.missingLast">（缺末日）</template>
                </div>
              </td>
              <td class="num">
                <span v-if="r.change !== null">
                  {{ r.change > 0 ? '+' : r.change < 0 ? '−' : '' }}{{ fmtNum(Math.abs(r.change), 1) }}%
                </span>
                <span v-else class="md-muted">—</span>
              </td>
              <td class="num">{{ r.count }} / {{ days.length }}</td>
              <td class="num">{{ r.k_min ?? '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <EmptyState
        v-else
        compact
        title="暂无可对比的数据"
        hint="先接入边与设备，等第一批日聚合到达。"
      />
    </section>
  </div>
</template>

<style scoped>
.error {
  color: var(--md-error);
  max-width: var(--content-max);
  margin: 0 auto var(--space-3);
}
.name {
  font: var(--md-title-small);
}
.sub {
  margin-top: 2px;
}
.small {
  font: var(--md-body-small);
}
</style>
