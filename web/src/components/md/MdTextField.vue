<script setup>
// Vue 的 v-model 桥到 @material/web 的 value/input。
defineOptions({ inheritAttrs: false })
defineProps({
  modelValue: { type: [String, Number], default: '' },
  label: { type: String, default: '' },
  type: { type: String, default: 'text' },
})
const emit = defineEmits(['update:modelValue'])
const onInput = (e) => emit('update:modelValue', e.target.value)
</script>

<template>
  <md-filled-text-field
    class="md-text-field"
    :value="modelValue"
    :label="label || undefined"
    :type="type"
    v-bind="$attrs"
    @input="onInput"
  />
</template>
