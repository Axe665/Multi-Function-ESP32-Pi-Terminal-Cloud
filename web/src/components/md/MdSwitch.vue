<script setup>
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  label: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])
const onChange = (e) => emit('update:modelValue', e.target.selected)
const toggle = () => {
  if (!props.disabled) emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <div class="md-switch-row">
    <md-switch
      :selected="modelValue"
      :disabled="disabled"
      :aria-label="label || undefined"
      touch-target="wrapper"
      @change="onChange"
    />
    <span v-if="label" class="md-switch-row__label" @click="toggle">
      {{ label }}
    </span>
  </div>
</template>
