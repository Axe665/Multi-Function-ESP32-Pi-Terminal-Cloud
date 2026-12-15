<script setup>
import { ref } from 'vue'
import BrandMark from './BrandMark.vue'
import Icon from './Icon.vue'
import MdTextField from './md/MdTextField.vue'
import { useTheme } from '../lib/theme'
import { auth, login, loginError, loggingIn } from '../lib/auth'

defineProps({ variant: { type: String, default: 'edge' } })

const { theme, toggleTheme } = useTheme()
const password = ref('')
const code = ref('')

async function submit() {
  if (await login(password.value, code.value)) window.location.reload()
}

// Enter 在文本框里提交；焦点在按钮上时交给按钮自己的 click，避免双发。
function onEnter(e) {
  if (e.target?.tagName !== 'MD-FILLED-TEXT-FIELD') return
  e.preventDefault()
  submit()
}
</script>

<template>
  <div class="login-wrap">
    <md-icon-button
      class="login-theme theme-toggle"
      :aria-label="theme === 'dark' ? '切到亮色' : '切到暗色'"
      :aria-pressed="theme === 'dark'"
      :title="theme === 'dark' ? '切到亮色' : '切到暗色'"
      @click="toggleTheme"
    >
      <Icon :key="theme" :name="theme === 'dark' ? 'light_mode' : 'dark_mode'" :size="24" />
    </md-icon-button>

    <form class="md-card login-card" @submit.prevent="submit" @keydown.enter="onEnter">
      <BrandMark :variant="variant" />
      <div class="login-heading">
        <h1>管理员登录</h1>
        <p class="md-muted">口令{{ auth.totp ? ' + 一次性验证码（TOTP）' : '' }}</p>
      </div>

      <MdTextField
        v-model="password"
        type="password"
        label="口令"
        autocomplete="current-password"
        required
      />
      <MdTextField
        v-if="auth.totp"
        v-model="code"
        label="验证码"
        inputmode="numeric"
        autocomplete="one-time-code"
        maxlength="6"
        required
      />
      <p v-if="loginError" class="login-error" role="alert">{{ loginError }}</p>

      <md-filled-button class="login-submit" type="button" :disabled="loggingIn" @click="submit">
        {{ loggingIn ? '登录中…' : '登录' }}
      </md-filled-button>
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
  width: min(420px, 100%);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding: var(--space-6);
}
.login-card h1 {
  font: var(--md-headline-small);
}
.login-heading {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}
.login-error {
  margin: 0;
  font: var(--md-body-small);
  color: var(--md-error);
}
.login-submit {
  width: 100%;
  margin-top: var(--space-1);
}
</style>
