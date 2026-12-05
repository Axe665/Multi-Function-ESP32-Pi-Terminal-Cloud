<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { useTheme } from '../lib/theme'
import EmptyState from './EmptyState.vue'

const props = defineProps({
  option: { type: Object, default: () => ({}) },
  height: { type: String, default: '280px' },
  label: { type: String, default: '图表' },
  // 拓扑这类带交互状态（缩放/拖动）的图必须 merge；数据图 notMerge 免得残留旧序列
  merge: { type: Boolean, default: false },
  // 没有序列时别留一张空坐标轴，暗色下看起来像渲染失败
  empty: { type: Boolean, default: false },
  emptyText: { type: String, default: '暂无数据' },
  emptyHint: { type: String, default: '' },
})

const host = ref(null)
const { theme } = useTheme()
let chart = null
let observer = null

function apply() {
  if (!chart) return
  if (props.empty) {
    chart.clear()
    return
  }
  const base = props.option || {}
  // tooltip 是 ECharts 自己画的，不读 CSS 变量；色值仍从 token 取，保持一处来源
  const css = getComputedStyle(document.documentElement)
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback
  const option = base.tooltip
    ? {
        ...base,
        tooltip: {
          backgroundColor: token('--md-surface-container-high', '#1e1e1e'),
          borderColor: token('--md-outline-variant', '#3a3a3a'),
          borderWidth: 1,
          padding: [8, 12],
          confine: true,
          textStyle: { fontSize: 12, color: token('--md-on-surface', '#eaeaea'), lineHeight: 20 },
          extraCssText: 'border-radius: 10px; box-shadow: 0 6px 16px rgba(0, 0, 0, 0.18);',
          ...base.tooltip,
        },
      }
    : base
  chart.setOption({ backgroundColor: 'transparent', ...option }, { notMerge: !props.merge })
}

onMounted(() => {
  chart = echarts.init(host.value, null, { renderer: 'canvas' })
  apply()
  observer = new ResizeObserver(() => chart && chart.resize())
  observer.observe(host.value)
})

watch(() => props.option, apply, { deep: true })
watch(() => props.empty, apply)
watch(theme, apply)

onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div class="chart-shell" :style="{ height }">
    <div ref="host" class="chart-host" role="img" :aria-label="label"></div>
    <EmptyState
      v-if="empty"
      class="chart-empty"
      :title="emptyText"
      :hint="emptyHint"
    />
  </div>
</template>

<style scoped>
.chart-shell {
  position: relative;
  width: 100%;
}
.chart-host {
  width: 100%;
  height: 100%;
}
.chart-empty {
  position: absolute;
  inset: 0;
  background: var(--md-card-bg);
}
</style>
