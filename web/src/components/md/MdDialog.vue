<script setup>
import { onMounted, ref, watch } from 'vue'

// 始终挂在 DOM 里，open 时才 show()，这样 md-dialog 的进出动画与焦点管理都走原生实现。
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const dlg = ref(null)

watch(
  () => props.modelValue,
  (open) => {
    if (!dlg.value) return
    if (open) dlg.value.show()
    else dlg.value.close()
  },
)

const onClosed = () => emit('update:modelValue', false)
onMounted(() => {
  if (props.modelValue) dlg.value?.show()
})
defineExpose({ close: () => emit('update:modelValue', false) })
</script>

<template>
  <md-dialog ref="dlg" @closed="onClosed">
    <div v-if="title" slot="headline">{{ title }}</div>
    <div slot="content" class="md-dialog-content"><slot /></div>
    <div v-if="$slots.actions" slot="actions" class="md-dialog-actions">
      <slot name="actions" />
    </div>
  </md-dialog>
</template>
