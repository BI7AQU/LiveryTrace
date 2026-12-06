<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { canWrite, loadAuth, loadHealth, loadSettings, logout, state } from './store'

const route = useRoute()
const router = useRouter()

const isLogin = computed(() => route.name === 'login')

const ALL_NAV = [
  { to: '/', label: '看板', key: 'dashboard', admin: false },
  { to: '/airspace', label: '空域', key: 'airspace', admin: false },
  { to: '/catalog', label: '图鉴', key: 'catalog', admin: false },
  { to: '/spots', label: '机位', key: 'spots', admin: false },
  { to: '/liveries', label: '涂装库', key: 'liveries', admin: true },
  { to: '/logs', label: '日志', key: 'logs', admin: true },
  { to: '/settings', label: '设置', key: 'settings', admin: true },
]

// 只读账号只能看看板/空域/图鉴/机位；管理页不出现
const navItems = computed(() =>
  ALL_NAV.filter((item) => !item.admin || canWrite()),
)

function onUnauthorized() {
  if (route.name === 'login') return
  state.user = null
  state.authChecked = true
  router.replace({ name: 'login', query: { next: route.fullPath } })
}

async function doLogout() {
  await logout()
  router.replace({ name: 'login' })
}

onMounted(async () => {
  window.addEventListener('lt:unauthorized', onUnauthorized)
  if (isLogin.value) return
  await loadAuth()
  if (!state.user && state.authRequired) {
    router.replace({ name: 'login', query: { next: route.fullPath } })
    return
  }
  try {
    await loadSettings()
  } catch (err) {
    console.error(err)
  }
  await loadHealth()
})

onBeforeUnmount(() => window.removeEventListener('lt:unauthorized', onUnauthorized))
</script>

<template>
  <header v-if="!isLogin" class="topbar">
    <router-link to="/" class="brand">
      <span class="brand-mark">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
          <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5L21 16Z" />
        </svg>
      </span>
      <span class="brand-text">
        拍摄飞机助手
        <small>LIVERYTRACE</small>
      </span>
    </router-link>

    <nav class="nav">
      <router-link
        v-for="item in navItems"
        :key="item.key"
        :to="item.to"
        class="nav-link"
      >{{ item.label }}</router-link>
    </nav>

    <div class="topbar-right">
      <span class="status-pill" :class="state.health?.ok ? 'ok' : 'bad'">
        <i class="dot" :class="state.health?.ok ? 'ok' : 'bad'"></i>
        {{ state.health?.ok ? '运行中' : '离线' }}
      </span>
      <span v-if="state.user" class="user-chip" :title="`已登录：${state.user.username}`">
        <span class="avatar">{{ (state.user.username || 'A').slice(0, 1).toUpperCase() }}</span>
        <router-link to="/settings#account" class="user-name">{{ state.user.username }}</router-link>
      </span>
      <button v-if="state.user && !state.user.auth_disabled" class="icon-btn" title="退出登录" @click="doLogout">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l-5-5 5-5M5 12h11"
                stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </div>
  </header>

  <router-view v-slot="{ Component }">
    <transition name="fade" mode="out-in">
      <component :is="Component" />
    </transition>
  </router-view>

  <footer class="app-footer">
    <a href="https://github.com/BI7AQU/LiveryTrace" target="_blank" rel="noreferrer">
      拍摄飞机助手 · LiveryTrace
    </a>
    <span class="foot-note">数据仅供参考</span>
    <span class="mono">v{{ state.health?.version || '' }}</span>
  </footer>

  <transition name="fade">
    <div v-if="state.toast" class="toast" :class="state.toastKind" role="status">
      {{ state.toast }}
    </div>
  </transition>
</template>

<style>
.toast {
  position: fixed;
  left: 50%;
  bottom: 26px;
  transform: translateX(-50%);
  padding: 10px 18px;
  border-radius: 0;
  background: #1b1e24;
  color: #fff;
  font-size: 13px;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.24);
  z-index: 9999;
  max-width: 70vw;
}
.toast.error { background: #a32d2d; }
</style>
