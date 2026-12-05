<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { checkAuth } from '../lib/auth'

// 凭据优先存库，env 只是库为空时的初始值；这里保存过就覆盖 env
const state = ref(null)
const current = ref('')
const password = ref('')
const confirm = ref('')
const totpOn = ref(false)
const totpKey = ref('')
const generated = ref(null)
const busy = ref(false)
const confirming = ref(false)
const message = ref('')
const failed = ref('')

const enabled = computed(() => Boolean(state.value?.required))
const canSave = computed(() =>
  password.value.length >= 8 && password.value === confirm.value
  && (!enabled.value || current.value.length > 0) && !busy.value)

async function load() {
  try {
    state.value = await api('/auth/config')
    totpOn.value = Boolean(state.value.totp)
  } catch (e) {
    failed.value = e.message
  }
}

async function save() {
  failed.value = ''
  message.value = ''
  if (password.value !== confirm.value) {
    failed.value = '两次输入的口令不一致'
    return
  }
  busy.value = true
  try {
    const body = { current: current.value, password: password.value }
    // 勾着但没填新密钥 = 沿用现有密钥；取消勾选 = 清除
    if (!totpOn.value) body.totp = ''
    else if (totpKey.value.trim()) body.totp = totpKey.value.trim()
    state.value = await api('/auth/config', { method: 'PUT', body })
    password.value = ''
    confirm.value = ''
    current.value = ''
    totpKey.value = ''
    generated.value = null
    totpOn.value = Boolean(state.value.totp)
    message.value = '已保存，下次打开需要登录'
    await checkAuth()
  } catch (e) {
    failed.value = e.message
  } finally {
    busy.value = false
  }
}

async function disable() {
  failed.value = ''
  message.value = ''
  busy.value = true
  try {
    state.value = await api('/auth/config',
      { method: 'PUT', body: { current: current.value, password: '' } })
    current.value = ''
    password.value = ''
    confirm.value = ''
    totpOn.value = false
    totpKey.value = ''
    generated.value = null
    message.value = '已关闭登录'
    confirming.value = false
    await checkAuth()
  } catch (e) {
    failed.value = e.message
  } finally {
    busy.value = false
  }
}

async function generate() {
  try {
    generated.value = await api('/auth/totp')
    totpKey.value = generated.value.secret
    totpOn.value = true
  } catch (e) {
    failed.value = e.message
  }
}

onMounted(load)
</script>

<template>
  <section class="md-card span-6">
    <div class="md-card-head">
      <h2>管理员登录</h2>
      <span class="meta">
        {{ enabled ? (state.totp ? '口令 + 动态码' : '仅口令') : '未启用' }}
      </span>
    </div>

    <p v-if="!enabled" class="note">
      未启用时控制台不需要登录，本机/内网可直接访问。设好口令后才会弹出登录页。
    </p>
    <p v-else-if="state.source === 'env'" class="note">
      当前凭据来自环境变量；在这里保存一次后，以库里这份为准。
    </p>

    <form class="form" @submit.prevent="save">
      <label v-if="enabled" class="md-field">
        <span>当前口令</span>
        <input v-model="current" type="password" autocomplete="current-password" />
      </label>
      <label class="md-field">
        <span>新口令</span>
        <input v-model="password" type="password" autocomplete="new-password" placeholder="至少 8 位" />
      </label>
      <label class="md-field">
        <span>确认新口令</span>
        <input v-model="confirm" type="password" autocomplete="new-password" />
      </label>

      <label class="check">
        <input v-model="totpOn" type="checkbox" />
        <span>启用动态码（TOTP）</span>
      </label>
      <template v-if="totpOn">
        <label class="md-field">
          <span>TOTP 密钥</span>
          <input v-model="totpKey" class="md-mono" placeholder="留空则沿用现有密钥" />
        </label>
        <p v-if="generated" class="md-muted small">
          把这串密钥加进验证器：
          <code class="md-mono">{{ generated.secret }}</code>
          <br />
          <span class="md-mono">{{ generated.uri }}</span>
        </p>
        <button type="button" class="md-btn md-btn--tonal" :disabled="busy" @click="generate">
          生成密钥
        </button>
      </template>

      <p v-if="failed" class="error">{{ failed }}</p>
      <p v-else-if="message" class="md-muted small">{{ message }}</p>

      <div class="actions">
        <button class="md-btn" type="submit" :disabled="!canSave">
          {{ enabled ? '保存新口令' : '启用登录' }}
        </button>
        <button v-if="enabled && !confirming" class="md-btn md-btn--tonal" type="button"
                :disabled="busy || !current" @click="confirming = true">
          关闭保护
        </button>
        <template v-else-if="confirming">
          <button class="md-btn md-btn--tonal" type="button"
                  :disabled="busy" @click="disable">
            确定关闭
          </button>
          <button class="md-btn" type="button" :disabled="busy" @click="confirming = false">
            取消
          </button>
        </template>
      </div>
    </form>
  </section>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}
.check {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  font: var(--md-body-medium);
  color: var(--md-on-surface);
  min-height: 32px;
  cursor: pointer;
}
.check input {
  width: 20px;
  height: 20px;
  accent-color: var(--md-primary);
}
.actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.small { font: var(--md-body-small); }
.note {
  margin: 0 0 var(--space-3);
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
}
.error { color: var(--md-error); margin: 0; font: var(--md-body-small); }
</style>
