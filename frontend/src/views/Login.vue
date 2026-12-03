<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { loadAuth, notify, setUser, state } from '../store'

const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const show = ref(false)
const loading = ref(false)
const error = ref('')

async function submit() {
  if (loading.value) return
  if (!username.value.trim() || !password.value) {
    error.value = '请输入用户名和密码'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const res = await api.login(username.value.trim(), password.value)
    setUser(res.user)
    notify(`欢迎回来，${res.user?.username || ''}`)
    const next = (route.query.next as string) || '/'
    await router.replace(next.startsWith('/') ? next : '/')
  } catch (err: any) {
    error.value = err?.message || '登录失败'
    password.value = ''
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await loadAuth(true)
  // Only bounce an actually-authenticated visitor; when auth is disabled we
  // still render the form so it stays reachable for screenshots/diagnostics.
  if (state.authRequired && state.user) {
    router.replace((route.query.next as string) || '/')
  }
})
</script>

<template>
  <div class="login-page">
    <section class="login-visual">
      <div class="lv-top">
        <span class="brand-mark lg">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
            <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5L21 16Z" />
          </svg>
        </span>
        <div>
          <b>LiveryTrace</b>
          <small>拍摄飞机助手</small>
        </div>
      </div>

      <div class="lv-copy">
        <h1>彩绘预测<br />航迹重现</h1>
        <p>
          把机场时刻表、涂装库与真实 ADS-B 航迹拼在一起，
          出门前就知道今天哪几架值得等。
        </p>
      </div>

      <div class="lv-art" aria-hidden="true">
        <svg viewBox="0 0 520 300" fill="none">
          <defs>
            <linearGradient id="lg-track" x1="0" y1="300" x2="520" y2="0">
              <stop offset="0" stop-color="#7ec8ff" stop-opacity="0.15" />
              <stop offset="0.5" stop-color="#7ec8ff" stop-opacity="0.85" />
              <stop offset="1" stop-color="#ffd27a" stop-opacity="0.9" />
            </linearGradient>
            <radialGradient id="lg-glow" cx="0.5" cy="0.5" r="0.5">
              <stop offset="0" stop-color="#8fd3ff" stop-opacity="0.35" />
              <stop offset="1" stop-color="#8fd3ff" stop-opacity="0" />
            </radialGradient>
          </defs>
          <circle cx="380" cy="150" r="150" fill="url(#lg-glow)" />
          <g stroke="#ffffff" stroke-opacity="0.1">
            <path d="M0 240h520M0 190h520M0 140h520M0 90h520" />
            <path d="M80 0v300M180 0v300M280 0v300M380 0v300M480 0v300" />
          </g>
          <path
            d="M28 262C120 250 150 196 226 168c62-23 96-88 168-118 36-15 66-20 96-18"
            stroke="url(#lg-track)" stroke-width="2.5" stroke-linecap="round"
            stroke-dasharray="1 0"
          />
          <circle cx="28" cy="262" r="4" fill="#7ec8ff" />
          <circle cx="490" cy="32" r="4" fill="#ffd27a" />
          <g transform="translate(348 76) rotate(28)">
            <path
              d="M0 -13 2.6 -3.5 12 0 2.6 3.5 0 13 -2.6 3.5 -12 0 -2.6 -3.5Z"
              fill="#ffffff" fill-opacity="0.92"
            />
          </g>
        </svg>
      </div>

      <div class="lv-foot">
        <span><i class="dot ok"></i> 开源数据源 · 无需密钥即可开始</span>
        <span class="mono">LIVERYTRACE / 2026</span>
      </div>
    </section>

    <section class="login-panel">
      <form class="login-card" @submit.prevent="submit">
        <div class="login-brand">
          <span class="brand-mark">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
              <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5L21 16Z" />
            </svg>
          </span>
          <div>
            <b class="login-title">拍摄飞机助手</b>
          </div>
        </div>

        <div class="field">
          <label>用户名</label>
          <input v-model="username" class="input" autocomplete="username" placeholder="请输入用户名" />
        </div>

        <div class="field">
          <label>密码</label>
          <div class="input-wrap">
            <input
              v-model="password"
              class="input"
              :type="show ? 'text' : 'password'"
              autocomplete="current-password"
              placeholder="请输入密码"
              autofocus
            />
            <button type="button" class="input-suffix" @click="show = !show">
              {{ show ? '隐藏' : '显示' }}
            </button>
          </div>
        </div>

        <div v-if="error" class="alert">{{ error }}</div>

        <button class="btn primary lg" type="submit" :disabled="loading">
          <i v-if="loading" class="spinner"></i>
          {{ loading ? '正在验证' : '进入看板' }}
        </button>

        <p class="login-note">
          登录后可在「设置 → 账号与安全」修改账号与密码。
        </p>
      </form>
    </section>
  </div>
</template>
