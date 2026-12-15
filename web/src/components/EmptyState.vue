<script setup>
defineProps({
  title: { type: String, default: '暂无数据' },
  hint: { type: String, default: '' },
  compact: { type: Boolean, default: false },
})
</script>

<template>
  <div class="empty-state" :class="{ 'empty-state--compact': compact }" role="status">
    <span class="empty-title">{{ title }}</span>
    <p v-if="hint" class="empty-hint">{{ hint }}</p>
    <slot />
  </div>
</template>

<style scoped>
.empty-state {
  height: 100%;
  min-height: 120px;
  display: grid;
  place-content: center;
  gap: var(--space-1);
  padding: var(--space-4);
  text-align: center;
}
.empty-state--compact {
  min-height: 64px;
  padding: var(--space-2) var(--space-3);
  gap: 0;
}
.empty-title {
  font: var(--md-title-small);
  color: var(--md-on-surface-variant);
}
.empty-state--compact .empty-title {
  font: var(--md-body-medium);
}
.empty-hint {
  max-width: 46ch;
  margin: 0 auto;
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
  opacity: 0.85;
}
</style>
