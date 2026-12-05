<script setup>
import { ref } from 'vue'
import BrandMark from './BrandMark.vue'
import Icon from './Icon.vue'
import { useTheme } from '../lib/theme'
import { auth, login, loginError, loggingIn } from '../lib/auth'

defineProps({ variant: { type: String, default: 'edge' } })

const { theme, toggleTheme } = useTheme()
const password = ref('')
const code = ref('')

async function submit() {
  if (await login(password.value, code.value)) window.location.reload()
}
</script>

<template>
  <div class="login-wrap">
    <button
      class="md-btn md-btn--icon login-theme"
      :aria-label="theme === 'dark' ? '切到亮色' : '切到暗色'"
      :aria-pressed="theme === 'dark'"
      :title="theme === 'dark' ? '切到亮色' : '切到暗色'"
      @click="toggleTheme"
    >
      <Icon :key="theme" :name="theme === 'dark' ? 'light_mode' : 'dark_mode'" :size="24" />
    </button>

    <form class="md-card login-card" @submit.prevent="submit">
      <BrandMark :variant="variant" />
      <h1>管理员登录</h1>
      <p class="md-muted">口令 + 一次性验证码（TOTP）</p>
      <label class="md-field">
        <span>口令</span>
        <input v-model="password" type="password" autocomplete="current-password" required />
      </label>
      <label v-if="auth.totp" class="md-field">
        <span>验证码</span>
        <input v-model="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required />
      </label>
      <p v-else class="md-muted">管理员未配置 TOTP，登录不可用。</p>
      <p v-if="loginError" class="login-error">{{ loginError }}</p>
      <button class="md-btn" type="submit" :disabled="loggingIn || !auth.totp">
        {{ loggingIn ? '登录中…' : '登录' }}
      </button>
    </form>
  </div>
</template>

<style scoped>
.login-wrap {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: var(--space-5);
  background: var(--md-surface);
}
.login-theme {
  position: fixed;
  top: var(--space-4);
  right: var(--space-4);
}
.login-card {
  width: min(380px, 100%);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding: var(--space-6);
}
.login-card h1 {
  font: var(--md-headline-small);
}
.login-error {
  margin: 0;
  font: var(--md-body-small);
  color: var(--md-error);
}
</style>
