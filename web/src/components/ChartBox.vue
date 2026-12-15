<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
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
  // 兼容 :on-click="fn" 写法；也支持 @click 事件
  onClick: { type: Function, default: null },
})
const emit = defineEmits(['click'])

const host = ref(null)
const { theme } = useTheme()
let chart = null
let observer = null

// 小图（140–160px）里的空状态按紧凑版排版，别把提示挤成两行。
const compactEmpty = computed(() => {
  const m = /^(\d+)px$/.exec(props.height)
  return Boolean(m) && Number(m[1]) <= 160
})

const reduceMotion = () =>
  typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches

function apply() {
  if (!chart) return
  if (props.empty) {
    chart.clear()
    return
  }
  const base = props.option || {}
  // tooltip 是 ECharts 自己画的，不读 CSS 变量；色值、圆角、阴影、字体都从 token 取
  const css = getComputedStyle(document.documentElement)
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback
  const option = base.tooltip
    ? {
        ...base,
        tooltip: {
          backgroundColor: token('--md-surface-container-high', '#e6e9df'),
          borderColor: token('--md-outline-variant', '#c3c8bb'),
          borderWidth: 1,
          padding: [8, 12],
          confine: true,
          className: 'md-chart-tooltip',
          textStyle: {
            fontSize: 12,
            fontFamily: token('--md-font', 'Roboto, sans-serif'),
            color: token('--md-on-surface', '#1a1c18'),
            lineHeight: 18,
          },
          extraCssText: `border-radius:${token('--md-shape-sm', '8px')};box-shadow:${token('--md-elev-2', '0 2px 6px rgba(0,0,0,.15)')};`,
          ...base.tooltip,
        },
      }
    : base
  chart.setOption(
    { backgroundColor: 'transparent', ...option, animation: reduceMotion() ? false : (option.animation ?? true) },
    { notMerge: !props.merge },
  )
}

onMounted(() => {
  chart = echarts.init(host.value, null, { renderer: 'canvas' })
  chart.on('click', (params) => {
    emit('click', params)
    props.onClick?.(params)
  })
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
      :compact="compactEmpty"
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
