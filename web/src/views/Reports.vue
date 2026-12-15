<script setup>
import { computed, onMounted, ref } from 'vue'
import { api, fmtDay, fmtNum, fmtTime } from '../api'
import PageLead from '../components/PageLead.vue'
import ChartBox from '../components/ChartBox.vue'
import EmptyState from '../components/EmptyState.vue'
import MdSelect from '../components/md/MdSelect.vue'
import { chartTokens, useTheme } from '../lib/theme'
import { useSnack } from '../components/useSnack'

const list = ref([])
const detail = ref(null)
const active = ref(null)
const health = ref(null)
const scope = ref('fleet')
const task = ref('weekly_narrative')
const busy = ref(false)
const error = ref('')
const { toast } = useSnack()

const scopeLabel = { fleet: '全网', edge: '单边', device: '单设备' }
const taskLabel = {
  weekly_narrative: '趋势解读',
  fleet_compare: '跨边对比',
  advice_digest: '本周三件事',
  wordcloud_label: '词云主题',
}
const scopeOptions = [ { value: 'fleet', label: '全网' }, { value: 'edge', label: '单边' } ]
const taskOptions = computed(() =>
  Object.entries(taskLabel).map(([value, label]) => ({ value, label })),
)

async function load() {
  try {
    list.value = await api('/ai/reports?limit=30')
    health.value = await api('/health').catch(() => null)
    const id = active.value || list.value[0]?.id
    if (id) await open(id)
  } catch (e) {
    error.value = e.message
  }
}

async function open(id) {
  active.value = id
  detail.value = await api(`/ai/reports/${id}`).catch(() => null)
}

async function regenerate() {
  if (!detail.value) return
  busy.value = true
  try {
    await api('/ai/reports', {
      method: 'POST',
      body: {
        scope: detail.value.scope,
        scope_id: detail.value.scope_id || undefined,
        task: detail.value.task || 'weekly_narrative',
        period: { from: detail.value.period_start, to: detail.value.period_end },
      },
    })
    toast('已按原区间重新生成')
    await load()
  } catch (e) {
    toast(`生成失败：${e.message}`)
  } finally {
    busy.value = false
  }
}

async function generate() {
  busy.value = true
  try {
    const body = { scope: scope.value, task: task.value }
    if (scope.value === 'edge') body.scope_id = list.value.find((r) => r.scope_id)?.scope_id || 'edge-lab-01'
    const out = await api('/ai/reports', { method: 'POST', body })
    if (out.queued) toast(`已排队：${out.job_id}`)
    else toast(`报告 #${out.id} 已生成`)
    await load()
  } catch (e) {
    toast(`生成失败：${e.message}`)
  } finally {
    busy.value = false
  }
}

onMounted(load)

// 没有边或还没有日聚合时，报告没有上游数据可写，别把用户引去「重新生成」。
const noData = computed(() => {
  if (!health.value) return false
  return !((health.value.edges || 0) > 0 && (health.value.ingested_rows || 0) > 0)
})
const emptyTitle = computed(() => (noData.value ? '还没有可生成报告的数据' : '选择一份报告查看详情'))
const emptyHint = computed(() => {
  if (noData.value) return '先让边接入并完成日聚合上报，报告才有内容可写。'
  if (list.value.length) return '在左侧列表选择一份报告；也可以在右上角生成新的报告。'
  return '点右上角「生成报告」生成第一份报告。'
})

const { theme } = useTheme()
const tk = computed(() => chartTokens(theme.value))
const byTask = computed(() =>
  Object.keys(taskLabel).map((k) => ({
    key: k,
    label: taskLabel[k],
    n: list.value.filter((r) => (r.task || 'weekly_narrative') === k).length,
  })),
)
const taskOption = computed(() => {
  const t = tk.value
  const rows = byTask.value.slice().reverse()
  return {
    grid: { left: 4, right: 40, top: 6, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'value', minInterval: 1,
      splitLine: { lineStyle: { color: t.split } },
      axisLabel: { fontSize: 12, color: t.axis },
    },
    yAxis: {
      type: 'category', data: rows.map((r) => r.label),
      axisLabel: { fontSize: 12, color: t.text },
      axisLine: { show: false }, axisTick: { show: false },
    },
    series: [{
      type: 'bar', data: rows.map((r) => r.n), barMaxWidth: 18,
      itemStyle: { color: t.line, borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', fontSize: 12, color: t.axis },
    }],
  }
})
const cacheHits = computed(() => {
  const hashes = list.value.map((r) => r.prompt_hash).filter(Boolean)
  return hashes.length - new Set(hashes).size
})
const used = computed(() => health.value?.api_tokens_used ?? 0)
const budget = computed(() => health.value?.api_budget ?? 0)
</script>

<template>
  <Teleport to="#appbar-actions">
    <MdSelect v-model="scope" label="范围" :options="scopeOptions" style="width: 130px" />
    <MdSelect v-model="task" label="类型" :options="taskOptions" style="width: 170px" />
    <md-filled-button type="button" :disabled="busy || noData" @click="generate">生成报告</md-filled-button>
  </Teleport>

  <p v-if="error" class="error">{{ error }}</p>

  <PageLead sub="默认使用本地模型；模型不可用时落规则模板，置信度标为低。" />

  <div class="md-grid">
    <section class="md-card span-4 reports">
      <div class="md-card-head">
        <h2>报告列表</h2>
        <span class="meta">{{ list.length }} 份</span>
      </div>
      <div v-if="list.length" class="rep-list">
        <button
          v-for="r in list"
          :key="r.id"
          type="button"
          class="rep"
          :class="{ 'rep--active': r.id === active }"
          :aria-current="r.id === active ? 'true' : undefined"
          @click="open(r.id)"
        >
          <span class="rep-top">
            <span class="rep-title">{{ taskLabel[r.task] || '趋势解读' }}</span>
            <span class="md-status" :class="r.status === 'fallback' ? 'md-status--notice' : 'md-status--idle'">
              {{ r.status === 'fallback' ? '规则兜底' : '模型生成' }}
            </span>
          </span>
          <span class="rep-scope">
            {{ scopeLabel[r.scope] || r.scope }}<template v-if="r.scope_id"> · {{ r.scope_id }}</template>
          </span>
          <span class="rep-period">{{ fmtDay(r.period_start) }} – {{ fmtDay(r.period_end) }}</span>
          <span class="rep-meta">{{ fmtTime(r.created_at) }} · {{ r.model }}</span>
        </button>
      </div>
      <EmptyState v-else compact title="还没有报告" hint="点右上角「生成报告」开始。" />
    </section>

    <section class="md-card span-8 reports">
      <template v-if="detail">
        <div class="ai-head">
          <div class="ai-meta">
            <span class="md-chip">{{ taskLabel[detail.task] || '趋势解读' }}</span>
            <span class="md-chip md-chip--idle">
              {{ scopeLabel[detail.scope] || detail.scope }}<template v-if="detail.scope_id"> · {{ detail.scope_id }}</template>
            </span>
            <span class="md-muted small">
              {{ fmtDay(detail.period_start || detail.content?.period?.from) }}
              – {{ fmtDay(detail.period_end || detail.content?.period?.to) }}
            </span>
          </div>
          <span
            class="md-status"
            :class="detail.content.confidence === 'high' ? 'md-status--ok' : 'md-status--notice'"
          >
            {{ detail.content.confidence === 'high' ? '高置信' : '规则模板' }}
          </span>
        </div>

        <div class="detail-title-row">
          <h2 class="headline">{{ detail.content.headline }}</h2>
          <md-filled-tonal-button
            type="button"
            :disabled="busy || noData"
            :title="noData ? '当前没有上游数据' : undefined"
            @click="regenerate"
          >按原区间重新生成</md-filled-tonal-button>
        </div>
        <p class="narrative">{{ detail.content.narrative }}</p>

        <div v-if="detail.content.findings?.length" class="md-list findings">
          <div v-for="(f, i) in detail.content.findings" :key="i" class="md-list-item">
            <span class="md-status" :class="f.risk === 'alert' ? 'md-status--notice' : 'md-status--idle'">
              {{ f.risk === 'alert' ? '告警' : '关注' }}
            </span>
            <div class="md-grow">
              <div class="finding-label">{{ f.label }}</div>
              <div class="md-muted small">{{ f.detail }}</div>
            </div>
          </div>
        </div>

        <ol v-if="detail.content.actions?.length" class="actions">
          <li v-for="(a, i) in detail.content.actions" :key="i">{{ a }}</li>
        </ol>

        <details class="tech">
          <summary>技术信息</summary>
          <dl class="tech-grid">
            <div>
              <dt>Prompt 哈希</dt>
              <dd class="md-mono">{{ detail.prompt_hash || '—' }}</dd>
            </div>
            <div>
              <dt>模型</dt>
              <dd>{{ detail.model || '—' }}</dd>
            </div>
            <div>
              <dt>状态</dt>
              <dd>{{ detail.status === 'fallback' ? '规则兜底' : '模型生成' }}</dd>
            </div>
            <div>
              <dt>Token</dt>
              <dd class="md-mono">{{ detail.tokens_in || 0 }} 输入 / {{ detail.tokens_out || 0 }} 输出</dd>
            </div>
            <div>
              <dt>报告编号</dt>
              <dd class="md-mono">#{{ detail.id }}</dd>
            </div>
            <div>
              <dt>生成于</dt>
              <dd>{{ fmtTime(detail.created_at, true) }}</dd>
            </div>
          </dl>
        </details>
      </template>
      <EmptyState v-else :title="emptyTitle" :hint="emptyHint">
        <md-filled-tonal-button
          v-if="!noData && !list.length"
          type="button"
          :disabled="busy"
          @click="generate"
        >生成报告</md-filled-tonal-button>
      </EmptyState>
    </section>

    <section class="md-card span-6">
      <div class="md-card-head">
        <h2>任务分布</h2>
        <span class="meta">{{ list.length }} 份报告</span>
      </div>
      <ChartBox
        :option="taskOption"
        height="200px"
        label="报告任务分布"
        :empty="!list.length"
        empty-text="还没有报告任务"
        empty-hint="生成报告后这里会显示任务类型分布。"
      />
    </section>

    <section class="md-card span-6">
      <div class="md-card-head">
        <h2>成本与缓存</h2>
        <span class="meta">公有 API 模式才计费</span>
      </div>
      <div class="md-list">
        <div class="md-list-item cost-item">
          <div class="md-grow">
            本月 token
            <div class="md-muted small">上限 {{ fmtNum(budget, 0) }}</div>
          </div>
          <span class="md-mono cost-value">{{ fmtNum(used, 0) }}</span>
        </div>
        <div class="md-list-item cost-item">
          <div class="md-grow">
            缓存命中
            <div class="md-muted small">同输入 24 h 内复用</div>
          </div>
          <span class="md-mono cost-value">{{ cacheHits }}</span>
        </div>
        <div class="md-list-item cost-item">
          <div class="md-grow">
            单次输入上限
            <div class="md-muted small">超出后先裁剪指标明细</div>
          </div>
          <span class="md-mono cost-value">8k</span>
        </div>
        <div class="md-list-item cost-item">
          <div class="md-grow">
            单次输出上限
            <div class="md-muted small">强约束 JSON</div>
          </div>
          <span class="md-mono cost-value">1k</span>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.error {
  color: var(--md-error);
  max-width: var(--content-max);
  margin: 0 auto var(--space-3);
}
.reports {
  align-self: start;
  min-width: 0;
}
.rep-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: min(62vh, 620px);
  overflow-y: auto;
  min-height: 0;
  padding-right: 2px;
}
.rep {
  display: flex;
  flex-direction: column;
  flex: 0 0 auto;
  gap: 2px;
  min-height: 56px;
  padding: var(--space-2) var(--space-3);
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--md-shape-sm);
  cursor: pointer;
  color: var(--md-on-surface);
  transition: background-color var(--md-dur-short) var(--md-ease);
}
.rep:hover {
  background: color-mix(in srgb, var(--md-on-surface) 6%, transparent);
}
.rep--active {
  background: var(--md-secondary-container);
  color: var(--md-on-secondary-container);
}
.rep-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  min-width: 0;
}
.rep-title {
  font: var(--md-title-small);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rep-scope {
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
  overflow-wrap: anywhere;
}
.rep-period {
  font: var(--md-label-medium);
  color: var(--md-on-surface);
}
.rep-meta {
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
  overflow-wrap: anywhere;
}
.rep--active .rep-scope,
.rep--active .rep-meta {
  color: inherit;
  opacity: 0.78;
}
.rep--active .rep-period {
  color: inherit;
}
.ai-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.ai-meta {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.detail-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
  margin: var(--space-4) 0 var(--space-2);
}
.headline {
  font: var(--md-title-large);
  margin: 0;
}
.narrative {
  font: var(--md-body-medium);
  color: var(--md-on-surface);
}
.findings {
  margin-top: var(--space-4);
}
.finding-label {
  font: var(--md-title-small);
}
.actions {
  margin: var(--space-4) 0;
  padding-left: 20px;
  color: var(--md-on-surface-variant);
  font: var(--md-body-medium);
}
.actions li + li {
  margin-top: var(--space-1);
}
.tech {
  margin-top: var(--space-4);
  padding-top: var(--space-3);
  border-top: 1px solid var(--md-outline-variant);
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
}
.tech summary {
  cursor: pointer;
  font: var(--md-label-large);
  color: var(--md-on-surface-variant);
  min-height: 32px;
  display: flex;
  align-items: center;
}
.tech-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--space-3) var(--space-4);
  margin: var(--space-3) 0 0;
}
.tech-grid dt {
  font: var(--md-label-small);
  color: var(--md-on-surface-variant);
}
.tech-grid dd {
  margin: 2px 0 0;
  color: var(--md-on-surface);
  overflow-wrap: anywhere;
}
.cost-item {
  grid-template-columns: minmax(0, 1fr) auto;
}
.cost-value {
  justify-self: end;
  text-align: right;
  color: var(--md-on-surface);
}
.small { font: var(--md-body-small); }
</style>
