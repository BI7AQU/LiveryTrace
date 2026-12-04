import { createRouter, createWebHistory } from 'vue-router'
import Dashboard from './views/Dashboard.vue'
import Liveries from './views/Liveries.vue'
import Settings from './views/Settings.vue'
import Logs from './views/Logs.vue'
import Spots from './views/Spots.vue'
import Airspace from './views/Airspace.vue'
import Catalog from './views/Catalog.vue'
import Login from './views/Login.vue'
import { canWrite, loadAuth, loadSettings, state } from './store'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'dashboard', component: Dashboard },
    { path: '/catalog', name: 'catalog', component: Catalog },
    { path: '/spots', name: 'spots', component: Spots },
    { path: '/airspace', name: 'airspace', component: Airspace },
    { path: '/liveries', name: 'liveries', component: Liveries, meta: { admin: true } },
    { path: '/logs', name: 'logs', component: Logs, meta: { admin: true } },
    { path: '/settings', name: 'settings', component: Settings, meta: { admin: true } },
    { path: '/login', name: 'login', component: Login },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  if (to.name === 'login') return true
  if (!state.authChecked) await loadAuth()
  if (state.authRequired && !state.user) {
    return { name: 'login', query: { next: to.fullPath } }
  }
  // 只读账号直接拦在路由层，避免手输 URL 进到管理页
  if (to.meta?.admin && !canWrite()) {
    return { name: 'dashboard' }
  }
  if (!state.ready) {
    try {
      await loadSettings()
    } catch {
      /* the page can still render its own error */
    }
  }
  return true
})

export default router
