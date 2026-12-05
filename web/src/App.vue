<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { routes } from './router'
import { useTheme } from './lib/theme'
import { auth, checkAuth, logout } from './lib/auth'
import BrandMark from './components/BrandMark.vue'
import Icon from './components/Icon.vue'
import LoginCard from './components/LoginCard.vue'

const route = useRoute()
const { theme, toggleTheme } = useTheme()

const navItems = routes
  .filter((r) => r.meta?.nav && !r.path.includes(':'))
  .map((r) => ({ to: r.path, label: r.meta.nav, icon: r.meta.icon }))

const activeNav = computed(() => route.meta?.nav)
const title = computed(() => route.meta?.title ?? '')

// 演示模式提示：数据由 mock 生成（文档 §8.5）
const demo = ref(false)
onMounted(async () => {
  await checkAuth()
  if (auth.value.required && !auth.value.authed) return
  try {
    const r = await fetch('/api/v1/health')
    if (r.ok) demo.value = Boolean((await r.json()).demo)
  } catch { /* 自检不可达时不挂提示 */ }
})

async function doLogout() {
  await logout()
  window.location.reload()
}
</script>

<template>
  <LoginCard v-if="auth.required && !auth.authed" variant="cloud" />
  <div v-else class="shell">
    <nav class="rail" aria-label="主导航">
      <RouterLink to="/" class="rail-brand" aria-label="Modular Terminal 云节点">
        <BrandMark variant="cloud" />
      </RouterLink>

      <RouterLink
        v-for="item in navItems"
        :key="item.to"
        :to="item.to"
        class="md-rail-item"
        :class="{ 'md-rail-item--active': activeNav === item.label }"
        :aria-current="activeNav === item.label ? 'page' : undefined"
      >
        <Icon :name="item.icon" :filled="activeNav === item.label" />
        <span>{{ item.label }}</span>
      </RouterLink>

    </nav>

    <div class="main">
      <header class="appbar">
        <span class="appbar-title" data-page-title>{{ title }}</span>
        <span v-if="demo" class="md-chip" role="status">演示数据</span>
        <div class="appbar-actions">
          <slot name="appbar"></slot>
          <button
            v-if="auth.required"
            class="md-btn md-btn--icon"
            aria-label="退出登录"
            title="退出登录"
            @click="doLogout"
          >
            <Icon name="logout" :size="24" />
          </button>
          <button
            class="md-btn md-btn--icon theme-toggle"
            :aria-label="theme === 'dark' ? '切到亮色' : '切到暗色'"
            :aria-pressed="theme === 'dark'"
            :title="theme === 'dark' ? '切到亮色' : '切到暗色'"
            @click="toggleTheme"
          >
            <Icon :key="theme" :name="theme === 'dark' ? 'light_mode' : 'dark_mode'" :size="24" />
          </button>
        </div>
      </header>

      <div v-if="!auth.required" class="auth-warn" role="status">
        <Icon name="lock_open" :size="18" />
        <span>未设管理员口令，控制台对本机/内网开放</span>
        <RouterLink to="/settings">去设置</RouterLink>
      </div>

      <main class="content" tabindex="-1">
        <RouterView />
      </main>
    </div>
  </div>
</template>
