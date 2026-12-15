<script setup>
import { computed } from 'vue'
import { auth } from '../lib/auth'
import PageLead from '../components/PageLead.vue'
import Icon from '../components/Icon.vue'
import AdminAuthCard from '../components/AdminAuthCard.vue'

const enabled = computed(() => Boolean(auth.value.required))
const statusText = computed(() => {
  if (!enabled.value) return '未启用'
  return auth.value.totp ? '口令 + 动态码' : '仅口令'
})
</script>

<template>
  <div class="settings-page">
    <PageLead sub="管理员口令与二次验证；未设口令时控制台对本机/内网开放。" />

    <div class="settings-layout">
      <div class="auth-col">
        <AdminAuthCard />
      </div>

      <aside class="md-card settings-side" aria-label="登录保护说明">
        <div class="md-card-head">
          <h2>登录保护</h2>
          <span class="md-status" :class="enabled ? 'md-status--ok' : 'md-status--notice'">
            {{ statusText }}
          </span>
        </div>
        <p class="side-note">
          未启用时，本机或内网可以直接访问控制台；启用后每次打开都需要先登录。
        </p>

        <div class="help-list">
          <div class="help-row">
            <span class="md-list-icon"><Icon name="lock_open" /></span>
            <div>
              <div class="help-title">口令</div>
              <div class="help-sub">至少 8 位；已启用时修改口令需要先填写当前口令。</div>
            </div>
          </div>
          <div class="help-row">
            <span class="md-list-icon"><Icon name="privacy_tip" /></span>
            <div>
              <div class="help-title">动态码（TOTP）</div>
              <div class="help-sub">可选。开启后用验证器生成动态码，登录时需要口令加动态码。</div>
            </div>
          </div>
          <div class="help-row">
            <span class="md-list-icon"><Icon name="info" /></span>
            <div>
              <div class="help-title">凭据来源</div>
              <div class="help-sub">环境变量只作为初始值；在这里保存一次后，以数据库里这份为准。</div>
            </div>
          </div>
        </div>

        <p class="side-note side-foot">
          关闭保护会立即移除登录要求；保存成功后，下次打开控制台需要重新登录。
        </p>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.settings-page {
  max-width: 1120px;
  margin: 0 auto;
}
.settings-layout {
  display: grid;
  grid-template-columns: minmax(0, 680px) minmax(280px, 360px);
  gap: var(--space-5);
  align-items: start;
  justify-content: space-between;
}
.auth-col {
  min-width: 0;
}
.settings-side {
  min-width: 0;
}
.side-note {
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
}
.help-list {
  display: flex;
  flex-direction: column;
  margin-top: var(--space-4);
}
.help-row {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-3) 0;
  border-top: 1px solid var(--md-outline-variant);
}
.help-row .md-list-icon {
  flex: none;
}
.help-title {
  font: var(--md-title-small);
  color: var(--md-on-surface);
}
.help-sub {
  margin-top: 2px;
  font: var(--md-body-small);
  color: var(--md-on-surface-variant);
}
.side-foot {
  margin-top: var(--space-3);
  padding-top: var(--space-3);
  border-top: 1px solid var(--md-outline-variant);
}

@media (max-width: 1099px) {
  .settings-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .settings-side {
    max-width: 680px;
  }
}
</style>
