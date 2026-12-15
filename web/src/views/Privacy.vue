<script setup>
import { computed, onMounted, ref } from 'vue'
import { api, fmtNum, fmtTime } from '../api'
import PageLead from '../components/PageLead.vue'
import KpiRow from '../components/KpiRow.vue'
import ChartBox from '../components/ChartBox.vue'
import EmptyState from '../components/EmptyState.vue'
import { chartTokens, useTheme } from '../lib/theme'

const audit = ref(null)
const error = ref('')
const { theme } = useTheme()
const tk = computed(() => chartTokens(theme.value))

// 数据在边界上的去向：入库 / 抑制 / 拦截
const flowOption = computed(() => {
  const t = tk.value
  const a = audit.value || {}
  const rows = [
    { label: '入库', n: a.rows_ingested || 0, color: t.line },
    { label: '被抑制（边自报）', n: a.reported_suppressed || 0, color: t.notice },
    { label: '云侧拦截', n: a.raw_rejected_local || 0, color: t.critical },
  ]
  return {
    grid: { left: 4, right: 56, top: 24, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis },
    },
    yAxis: {
      type: 'category', data: rows.map((r) => r.label),
      axisLabel: { fontSize: 12, color: t.text },
      axisLine: { show: false }, axisTick: { show: false },
    },
    series: [{
      type: 'bar', barMaxWidth: 20,
      data: rows.map((r) => ({ value: r.n, itemStyle: { color: r.color, borderRadius: [0, 4, 4, 0] } })),
      label: {
        show: true, position: 'right', fontSize: 12, color: t.axis,
        formatter: (p) => p.value.toLocaleString(),
      },
    }],
  }
})

const flowEmpty = computed(() => {
  const a = audit.value
  if (!a) return true
  return !((a.rows_ingested || 0) + (a.reported_suppressed || 0) + (a.raw_rejected_local || 0))
})

onMounted(async () => {
  try {
    audit.value = await api('/privacy/audit')
  } catch (e) {
    error.value = e.message
  }
})

const kpis = computed(() => {
  const a = audit.value || {}
  return [
    { label: '观测到的最小 k', value: a.k_min_seen ?? '—', note: `门槛 ${a.k_min ?? 5}` },
    { label: '被抑制的桶', value: fmtNum(a.reported_suppressed ?? 0, 0), note: '边自报，k<5 未离开端' },
    { label: '云侧拦截', value: a.raw_rejected_local ?? 0, note: '云端实际 422 的次数' },
    { label: '边自报拦截', value: a.reported_raw_rejected ?? 0, note: '边自己统计，未独立核实' },
    { label: '已入库行', value: fmtNum(a.rows_ingested ?? 0, 0), note: '全部是日聚合' },
    { label: '报告生成记录', value: a.report_count ?? a.exports?.length ?? 0, note: '云端保留的报告份数' },
  ]
})

const K_ORDER = ['<5', '5', '6-7', '8-9', '10+']
const kRows = computed(() => {
  const dist = audit.value?.k_distribution || {}
  const max = Math.max(1, ...Object.values(dist))
  const keys = Object.keys(dist).sort((a, b) => {
    const ia = K_ORDER.indexOf(a)
    const ib = K_ORDER.indexOf(b)
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib)
  })
  return keys.map((label) => ({
    label: label === '5' ? 'k = 5' : label.startsWith('<') ? `k ${label}` : `k = ${label}`,
    n: dist[label],
    pct: Math.round((dist[label] / max) * 100),
  }))
})
</script>

<template>
  <Teleport to="#appbar-actions">
    <span class="md-chip">门槛 k ≥ {{ audit?.k_min ?? 5 }}</span>
  </Teleport>

  <p v-if="error" class="error">{{ error }}</p>

  <PageLead :sub="`云端只保存日聚合、建议文本和计数，保留 ${audit?.retention_days ?? '—'} 天。`" />

  <div class="md-grid">
    <KpiRow v-if="audit" :items="kpis" />

    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>数据在边界上的去向</h2>
        <span class="meta">计数累积，只增不减</span>
      </div>
      <ChartBox
        :option="flowOption"
        height="170px"
        label="数据在边界上的去向"
        :empty="flowEmpty"
        empty-text="暂无边界流量记录"
        empty-hint="边完成日聚合上报后，这里会区分入库、边自报抑制与云侧拦截。"
      />
    </section>

    <section class="md-card span-6">
      <div class="md-card-head">
        <h2>k 值分布</h2>
        <span class="meta">{{ audit?.rows ?? 0 }} 行日聚合</span>
      </div>
      <div v-if="kRows.length" class="bars">
        <div v-for="r in kRows" :key="r.label" class="bar">
          <span class="bar-label">{{ r.label }}</span>
          <span class="bar-track"><span class="bar-fill" :style="{ width: r.pct + '%' }"></span></span>
          <span class="bar-num">{{ r.n }}</span>
        </div>
      </div>
      <EmptyState v-else compact title="暂无 k 值分布" hint="入库日聚合后会出现分布。" />
      <p class="md-muted small note">
        分布里没有低于 5 的桶：低于门槛的行在端侧已丢弃，边只上报抑制计数。
      </p>
      <div class="k-sum small">
        <span>共 {{ audit?.rows ?? 0 }} 个桶</span>
        <span>低于门槛 0 个</span>
      </div>
    </section>

    <section class="md-card span-6">
      <div class="md-card-head">
        <h2>字段白名单</h2>
        <span class="meta">摄取时强校验</span>
      </div>
      <div class="field-group">
        <h3 class="field-title">保留 <span class="count">{{ (audit?.fields_kept || []).length }} 个</span></h3>
        <p class="tags">
          <span v-for="f in audit?.fields_kept || []" :key="f" class="md-chip field-chip">{{ f }}</span>
        </p>
      </div>
      <div class="field-group">
        <h3 class="field-title">拒收 <span class="count">{{ (audit?.fields_rejected || []).length }} 个</span></h3>
        <p class="tags">
          <span v-for="f in audit?.fields_rejected || []" :key="f" class="md-chip field-chip">{{ f }}</span>
        </p>
      </div>
      <p class="md-muted small note">
        载荷里出现任一个拒收字段，整份报表被拒收并记一次拦截，不做「过滤后放行」。
      </p>
    </section>

    <section class="md-card span-12">
      <div class="md-card-head">
        <h2>导出记录</h2>
        <span class="meta">{{ audit?.exports?.length || 0 }} 条</span>
      </div>
      <div v-if="audit?.exports?.length" class="md-table-wrap">
        <table class="md-table">
          <thead>
            <tr>
              <th scope="col">时间</th>
              <th scope="col">动作</th>
              <th scope="col">对象</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in audit.exports" :key="'x' + a.id">
              <td class="md-mono">{{ fmtTime(a.created_at, true) }}</td>
              <td>{{ a.action }}</td>
              <td class="md-mono">{{ a.target }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <EmptyState v-else compact title="还没有导出记录" hint="出现导出动作后会记录在这里。" />

      <div class="md-card-head log-head">
        <h2>审计日志</h2>
        <span class="meta">最近 {{ audit?.audit?.length || 0 }} 条</span>
      </div>
      <div v-if="audit?.audit?.length" class="md-table-wrap log-wrap">
        <table class="md-table md-table--sticky">
          <thead>
            <tr>
              <th scope="col">时间</th>
              <th scope="col">动作</th>
              <th scope="col">对象</th>
              <th scope="col">详情</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in audit.audit" :key="a.id">
              <td class="md-mono">{{ fmtTime(a.created_at, true) }}</td>
              <td>{{ a.action }}</td>
              <td class="md-mono">{{ a.target }}</td>
              <td class="md-muted detail">
                {{ typeof a.detail === 'string' ? a.detail : JSON.stringify(a.detail) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <EmptyState v-else compact title="还没有审计记录" hint="动作发生后会记录在这里。" />
    </section>
  </div>
</template>

<style scoped>
.error {
  color: var(--md-error);
  max-width: var(--content-max);
  margin: 0 auto var(--space-3);
}
.bars {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-height: 120px;
  justify-content: space-around;
}
.bar {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr) 56px;
  align-items: center;
  gap: var(--space-2);
}
.bar-label {
  font: var(--md-label-medium);
  color: var(--md-on-surface-variant);
}
.bar-track {
  height: 8px;
  border-radius: var(--md-shape-full);
  background: var(--md-surface-container-highest);
  overflow: hidden;
}
.bar-fill {
  display: block;
  height: 100%;
  background: var(--md-primary);
}
.bar-num {
  text-align: right;
  font-family: var(--md-mono);
  font-size: 12px;
  color: var(--md-on-surface-variant);
}
.field-group {
  margin-top: var(--space-3);
}
.field-title {
  font: var(--md-title-small);
  color: var(--md-on-surface);
  margin: 0;
}
.field-title .count {
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
  margin-left: var(--space-1);
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 0;
}
.field-chip {
  height: 28px;
  padding: 0 10px;
  font-family: var(--md-mono);
  font-size: 12px;
}
.note {
  margin-top: var(--space-3);
}
.small {
  font: var(--md-body-small);
}
.k-sum {
  display: flex;
  justify-content: space-between;
  gap: var(--space-3);
  margin-top: var(--space-3);
  color: var(--md-on-surface);
  font-variant-numeric: tabular-nums;
}
.log-head {
  margin-top: var(--space-5);
}
.log-wrap {
  max-height: 320px;
}
.detail {
  max-width: 420px;
  overflow-wrap: anywhere;
}
</style>
