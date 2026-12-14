<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { routes } from './router'
import { useTheme } from './lib/theme'
import { auth, checkAuth, logout } from './lib/auth'
import BrandMark from './components/BrandMark.vue'
import Icon from './components/Icon.vue'
import LoginCard from './components/LoginCard.vue'
import Snackbar from './components/Snackbar.vue'

const route = useRoute()
const { theme, toggleTheme } = useTheme()
const mainEl = ref(null)

const navItems = routes
  .filter((r) => r.meta?.nav && !r.path.includes(':'))
  .map((r) => ({ to: r.path, label: r.meta.nav, icon: r.meta.icon }))

const activeNav = computed(() => route.meta?.nav)
const title = computed(() => route.meta?.title ?? '')

// 未设口令时所有页面给同一条 tonal 提示，设置页自己就是入口，不显示。
const showAuthWarn = computed(() => !auth.value.required && route.path !== '/settings')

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

// 路由切换后把焦点交给主内容，键盘/读屏用户不用再 Tab 过整个导航。
watch(
  () => route.fullPath,
  async () => {
    await nextTick()
    mainEl.value?.focus({ preventScroll: true })
    if (mainEl.value) mainEl.value.scrollTop = 0
  },
)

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
        <span class="md-rail-indicator">
          <Icon :name="item.icon" :filled="activeNav === item.label" />
        </span>
        <span class="md-rail-label">{{ item.label }}</span>
      </RouterLink>

      <span class="rail-spacer"></span>
    </nav>

    <div class="main">
      <header class="appbar">
        <h1 class="appbar-title" data-page-title>{{ title }}</h1>

        <div class="appbar-actions">
          <!-- 页面动作/筛选 Teleport 到这里，保持顶栏只有一个动作区 -->
          <div id="appbar-actions" class="appbar-page-actions">
            <slot name="appbar"></slot>
          </div>

          <span v-if="demo" class="md-status md-status--notice" role="status">演示数据</span>

          <md-icon-button
            v-if="auth.required"
            aria-label="退出登录"
            title="退出登录"
            @click="doLogout"
          >
            <Icon name="logout" :size="24" />
          </md-icon-button>
          <md-icon-button
            class="theme-toggle"
            :aria-label="theme === 'dark' ? '切到亮色' : '切到暗色'"
            :aria-pressed="theme === 'dark'"
            :title="theme === 'dark' ? '切到亮色' : '切到暗色'"
            @click="toggleTheme"
          >
            <Icon :key="theme" :name="theme === 'dark' ? 'light_mode' : 'dark_mode'" :size="24" />
          </md-icon-button>
        </div>
      </header>

      <div v-if="showAuthWarn" class="auth-warn" role="status">
        <Icon name="lock_open" :size="20" />
        <span>未设管理员口令，控制台对本机/内网开放。</span>
        <RouterLink to="/settings" class="auth-warn__action">去设置口令</RouterLink>
      </div>

      <main ref="mainEl" class="content" tabindex="-1">
        <RouterView />
      </main>

      <Snackbar />
    </div>
  </div>
</template>
