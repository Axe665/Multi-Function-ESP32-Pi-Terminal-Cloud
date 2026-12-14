<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { checkAuth } from '../lib/auth'
import MdDialog from './md/MdDialog.vue'
import MdSwitch from './md/MdSwitch.vue'
import MdTextField from './md/MdTextField.vue'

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

// Enter 在文本框里保存；焦点在按钮上时交给按钮自己的 click，避免双发。
function onEnter(e) {
  if (e.target?.tagName !== 'MD-FILLED-TEXT-FIELD') return
  e.preventDefault()
  save()
}

function askDisable() {
  failed.value = ''
  message.value = ''
  confirming.value = true
}
</script>

<template>
  <section class="md-card span-6 admin-auth">
    <div class="md-card-head">
      <h2>管理员登录</h2>
      <span class="md-status" :class="enabled ? 'md-status--ok' : 'md-status--notice'">
        {{ enabled ? (state.totp ? '口令 + 动态码' : '仅口令') : '未启用' }}
      </span>
    </div>

    <p v-if="!enabled" class="note">
      未启用时控制台不需要登录，本机/内网可直接访问。设好口令后才会弹出登录页。
    </p>
    <p v-else-if="state.source === 'env'" class="note">
      当前凭据来自环境变量；在这里保存一次后，以库里这份为准。
    </p>

    <form class="form" @submit.prevent="save" @keydown.enter="onEnter">
      <MdTextField
        v-if="enabled"
        v-model="current"
        type="password"
        label="当前口令"
        autocomplete="current-password"
      />
      <MdTextField
        v-model="password"
        type="password"
        label="新口令"
        autocomplete="new-password"
        supporting-text="至少 8 位"
      />
      <MdTextField
        v-model="confirm"
        type="password"
        label="确认新口令"
        autocomplete="new-password"
      />

      <MdSwitch v-model="totpOn" label="启用动态码（TOTP）" />

      <template v-if="totpOn">
        <MdTextField
          v-model="totpKey"
          label="TOTP 密钥"
          placeholder="留空则沿用现有密钥"
        />
        <div v-if="generated" class="generated">
          <p class="md-muted small">把这串密钥加进验证器：</p>
          <code class="md-mono">{{ generated.secret }}</code>
          <code class="md-mono uri">{{ generated.uri }}</code>
        </div>
        <div>
          <md-filled-tonal-button type="button" :disabled="busy" @click="generate">生成密钥</md-filled-tonal-button>
        </div>
      </template>

      <p v-if="failed" class="feedback feedback--error" role="alert">{{ failed }}</p>
      <p v-else-if="message" class="feedback feedback--ok" role="status" aria-live="polite">
        {{ message }}
      </p>

      <div class="actions">
        <md-filled-button type="button" :disabled="!canSave" @click="save">
          {{ enabled ? '保存新口令' : '启用登录' }}
        </md-filled-button>
        <md-text-button
          v-if="enabled"
          class="danger"
          type="button"
          :disabled="busy || !current"
          @click="askDisable"
        >
          关闭保护
        </md-text-button>
      </div>
    </form>

    <MdDialog v-model="confirming" title="关闭登录保护？">
      <p class="md-muted">
        关闭后控制台不再要求口令，本机或内网可直接访问。确定继续？
      </p>
      <p v-if="failed" class="feedback feedback--error" role="alert">{{ failed }}</p>
      <template #actions>
        <md-text-button type="button" @click="confirming = false">取消</md-text-button>
        <md-filled-button class="danger-filled" type="button" :disabled="busy" @click="disable">
          确定关闭
        </md-filled-button>
      </template>
    </MdDialog>
  </section>
</template>

<style scoped>
.admin-auth {
  max-width: 640px;
}
.form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  margin-bottom: var(--space-4);
}
.actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.small { font: var(--md-body-small); }
.note {
  margin: 0 0 var(--space-4);
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
}
.feedback {
  margin: 0;
  font: var(--md-body-small);
}
.feedback--error { color: var(--md-error); }
.feedback--ok { color: var(--md-ok); }
.generated {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-3);
  border-radius: var(--md-shape-sm);
  background: var(--md-surface-container-high);
}
.generated .uri {
  word-break: break-all;
}
.danger {
  --md-text-button-label-text-color: var(--md-error);
  --md-text-button-hover-label-text-color: var(--md-error);
  --md-text-button-focus-label-text-color: var(--md-error);
  --md-text-button-hover-state-layer-color: var(--md-error);
  --md-text-button-pressed-state-layer-color: var(--md-error);
}
.danger-filled {
  --md-filled-button-container-color: var(--md-error);
  --md-filled-button-label-text-color: var(--md-on-error);
  --md-filled-button-hover-label-text-color: var(--md-on-error);
  --md-filled-button-focus-label-text-color: var(--md-on-error);
}
</style>
