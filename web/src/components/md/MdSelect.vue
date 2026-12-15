<script setup>
// options: [{ value, label }]；值统一按字符串回来，数字由调用方转。
defineOptions({ inheritAttrs: false })
defineProps({
  modelValue: { type: [String, Number], default: '' },
  label: { type: String, default: '' },
  options: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue'])
const onChange = (e) => emit('update:modelValue', e.target.value)
</script>

<template>
  <md-filled-select
    class="md-select"
    :value="String(modelValue)"
    :label="label || undefined"
    v-bind="$attrs"
    @change="onChange"
  >
    <md-select-option v-for="o in options" :key="o.value" :value="String(o.value)">
      <div slot="headline">{{ o.label }}</div>
    </md-select-option>
  </md-filled-select>
</template>
