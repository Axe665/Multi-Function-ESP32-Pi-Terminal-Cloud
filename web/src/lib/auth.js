import { ref } from 'vue'

// 三个状态都来自 /api/v1/auth/state；没配口令时 required=false，页面照常打开
export const auth = ref({ required: false, totp: false, authed: true })
export const loginError = ref('')
export const loggingIn = ref(false)

export async function checkAuth() {
  try {
    const r = await fetch('/api/v1/auth/state')
    if (r.ok) auth.value = await r.json()
  } catch {
    // 接口不可达时保持原状，让页面自己报错，别把登录页当成唯一出口
  }
}

export async function login(password, code) {
  loggingIn.value = true
  loginError.value = ''
  try {
    const r = await fetch('/api/v1/auth/login', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ password, code }),
    })
    if (!r.ok) {
      loginError.value = (await r.json().catch(() => ({}))).detail || '登录失败'
      return false
    }
    auth.value = { ...auth.value, authed: true }
    return true
  } catch (e) {
    loginError.value = e.message
    return false
  } finally {
    loggingIn.value = false
  }
}

export async function logout() {
  try {
    await fetch('/api/v1/auth/logout', { method: 'POST' })
  } catch {
    // 网络失败也要回到登录页：下一次请求会被服务端拦下
  }
  auth.value = { ...auth.value, authed: false }
}
