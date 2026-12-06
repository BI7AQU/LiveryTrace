<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api } from '../api'
import { canWrite, loadSettings, notify, setUser, state } from '../store'
import type { ProviderInfo, UserRow } from '../types'

const draft = ref<any>(null)
const saving = ref(false)
const testing = reactive<Record<string, { ok: boolean; message: string; ms: number } | 'loading'>>({})
const dirty = ref(false)

const watchInput = ref('')

// draft 重新加载（保存成功）后回填清洗过的值
watch(
  draft,
  (d) => {
    const list = d?.general?.watch_airlines
    watchInput.value = Array.isArray(list) ? list.join(', ') : ''
  },
  { immediate: true },
)

const CODE_RE = /^[A-Z0-9]{2}$/

function setWatch(value: string) {
  const list = value
    .split(/[,，\s、]+/)
    .map((x) => x.trim().toUpperCase())
    .filter(Boolean)
  // 只接受两位 IATA 码，三字码（ICAO）一律忽略
  draft.value.general.watch_airlines = Array.from(new Set(list.filter((x) => CODE_RE.test(x))))
  markDirty()
}

function checkWatch() {
  const bad = value2codes(watchInput.value).filter((x) => !CODE_RE.test(x))
  if (bad.length) notify(`只支持两位 IATA 码，已忽略 ${bad.join('、')}`, 'error')
}

function value2codes(value: string): string[] {
  return value
    .split(/[,，\s、]+/)
    .map((x) => x.trim().toUpperCase())
    .filter(Boolean)
}

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v))

const LABELS: Record<string, string> = {
  base_url: '接口地址',
  mirrors: '备用镜像（英文逗号分隔）',
  proxy: '中转代理（留空=直连，支持 {url} 占位）',
  browser: '浏览器路径（留空自动探测）',
  api_key: 'API Key',
  client_id: 'Client ID',
  client_secret: 'Client Secret',
  pages: '翻页数',
  limit: '单次条数上限',
  timeout: '超时（秒）',
  radius_m: '默认查询半径（米）',
}

const providers = computed<ProviderInfo[]>(() => state.catalog)

function markDirty() {
  dirty.value = true
}

async function save() {
  saving.value = true
  try {
    const res = await api.saveSettings({ general: draft.value.general, map: draft.value.map, providers: draft.value.providers })
    state.config = res.config
    draft.value = clone(res.config)
    dirty.value = false
    notify('设置已保存')
    await loadSettings(true)
  } catch (err: any) {
    notify(err.message, 'error')
  } finally {
    saving.value = false
  }
}

async function test(id: string) {
  testing[id] = 'loading'
  try {
    const res = await api.testProvider(id)
    testing[id] = { ok: !!res.ok, message: res.message || '', ms: res.ms || 0 }
  } catch (err: any) {
    testing[id] = { ok: false, message: err.message, ms: 0 }
  }
}

async function clearCache() {
  try {
    const res = await api.clearCache()
    notify(`已清理 ${res.cleared} 条缓存`)
  } catch (err: any) {
    notify(err.message, 'error')
  }
}

const account = reactive({ current: '', username: '', password: '', confirm: '' })
const accountSaving = ref(false)
const accountError = ref('')

async function saveAccount() {
  accountError.value = ''
  if (!account.current) {
    accountError.value = '请输入当前密码'
    return
  }
  if (account.password && account.password.length < 6) {
    accountError.value = '新密码至少 6 位'
    return
  }
  if (account.password !== account.confirm) {
    accountError.value = '两次输入的新密码不一致'
    return
  }
  accountSaving.value = true
  try {
    const res = await api.changeCredentials({
      current_password: account.current,
      username: account.username || state.user?.username || 'admin',
      new_password: account.password,
    })
    setUser(res.user)
    account.current = ''
    account.password = ''
    account.confirm = ''
    notify('账号信息已更新')
  } catch (err: any) {
    accountError.value = err.message
  } finally {
    accountSaving.value = false
  }
}

const users = ref<UserRow[]>([])
const usersError = ref('')
const userBusy = ref(false)
const newUser = reactive({ username: '', password: '', role: 'viewer' })

async function loadUsers() {
  if (!canWrite()) return
  try {
    const res = await api.users()
    users.value = (res.users || []) as UserRow[]
    usersError.value = ''
  } catch (err: any) {
    usersError.value = err.message
  }
}

async function addUser() {
  usersError.value = ''
  if (!newUser.username.trim() || newUser.password.length < 4) {
    usersError.value = '用户名必填，密码至少 4 位'
    return
  }
  userBusy.value = true
  try {
    await api.createUser({ ...newUser, username: newUser.username.trim() })
    notify(`已创建用户 ${newUser.username}`)
    newUser.username = ''
    newUser.password = ''
    newUser.role = 'viewer'
    await loadUsers()
  } catch (err: any) {
    usersError.value = err.message
  } finally {
    userBusy.value = false
  }
}

async function setRole(user: UserRow, role: 'admin' | 'viewer') {
  if (role === user.role) return
  userBusy.value = true
  try {
    await api.updateUser(user.username, { role })
    notify(`${user.username} 现在是${role === 'admin' ? '管理员' : '只读账号'}`)
    await loadUsers()
  } catch (err: any) {
    usersError.value = err.message
  } finally {
    userBusy.value = false
  }
}

async function resetPassword(user: UserRow) {
  const password = window.prompt(`为 ${user.username} 设置新密码（至少 4 位）`)
  if (!password) return
  if (password.length < 4) {
    usersError.value = '密码至少 4 位'
    return
  }
  userBusy.value = true
  try {
    await api.updateUser(user.username, { password })
    notify(`${user.username} 的密码已重置`)
  } catch (err: any) {
    usersError.value = err.message
  } finally {
    userBusy.value = false
  }
}

async function removeUser(user: UserRow) {
  if (!window.confirm(`删除用户 ${user.username}？该账号会立即失去访问权限。`)) return
  userBusy.value = true
  try {
    await api.deleteUser(user.username)
    notify(`已删除 ${user.username}`)
    await loadUsers()
  } catch (err: any) {
    usersError.value = err.message
  } finally {
    userBusy.value = false
  }
}

function fmtTime(stamp: number): string {
  if (!stamp) return '—'
  return new Date(stamp * 1000).toLocaleString('zh-CN', { hour12: false })
}

onMounted(async () => {
  await loadSettings()
  draft.value = clone(state.config)
  account.username = state.user?.username || 'admin'
  await loadUsers()
})

const preset = computed(() => draft.value?.map?.preset || 'osm')
const needKey = computed(() => state.presets.find((p) => p.id === preset.value)?.needs_key)
const keyField = computed(() => state.presets.find((p) => p.id === preset.value)?.key_field)
</script>

<template>
  <div class="page stack" style="gap: 16px" v-if="draft">
    <div class="spread">
      <div>
        <h1 class="page-title">设置</h1>
      </div>
      <div class="row">
        <span v-if="dirty" class="tiny" style="color: var(--gold)">有未保存的修改</span>
        <button class="btn primary" :disabled="saving" @click="save">
          <i v-if="saving" class="spinner"></i>{{ saving ? '保存中' : '保存设置' }}
        </button>
      </div>
    </div>

    <section class="card" id="account">
      <div class="card-head">
        账号与安全
        <span class="tiny muted" style="margin-left: auto">
          {{ state.user?.auth_disabled ? '鉴权已通过环境变量关闭' : `当前角色：${state.user?.role === 'admin' ? '管理员' : '只读'}` }}
        </span>
      </div>
      <div class="card-body">
        <div v-if="state.user?.default_password" class="alert warn" style="margin-bottom: 12px">
          当前仍是默认密码 <code class="code">admin</code>。如果这个实例会暴露到局域网或公网，请立即修改。
        </div>
        <div v-if="!state.user?.auth_disabled" class="account-grid">
          <div class="field">
            <label>用户名</label>
            <input v-model="account.username" class="input" autocomplete="username" />
          </div>
          <div class="field">
            <label>当前密码 *</label>
            <input v-model="account.current" class="input" type="password" autocomplete="current-password" placeholder="验证身份" />
          </div>
          <div class="field">
            <label>新密码（留空则不修改）</label>
            <input v-model="account.password" class="input" type="password" autocomplete="new-password" placeholder="至少 6 位" />
          </div>
          <div class="field">
            <label>确认新密码</label>
            <input v-model="account.confirm" class="input" type="password" autocomplete="new-password" />
          </div>
        </div>
        <div v-if="accountError" class="alert" style="margin-top: 10px">{{ accountError }}</div>
        <div class="spread" style="margin-top: 12px">
          <button v-if="!state.user?.auth_disabled" class="btn primary" :disabled="accountSaving" @click="saveAccount">
            <i v-if="accountSaving" class="spinner"></i>{{ accountSaving ? '保存中' : '更新账号' }}
          </button>
        </div>
      </div>
    </section>


    <section v-if="canWrite() && !state.user?.auth_disabled" class="card">
      <div class="card-head">
        用户与权限
      </div>
      <div class="card-body">
        <table class="data users-table">
          <thead>
            <tr>
              <th style="width: 150px">用户名</th>
              <th style="width: 120px">角色</th>
              <th style="width: 150px">最近登录</th>
              <th style="width: 150px">创建时间</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="user in users" :key="user.username">
              <td class="mono">
                <b>{{ user.username }}</b>
                <span v-if="user.username === state.user?.username" class="chip sm">当前</span>
              </td>
              <td>
                <select
                  class="input sm"
                  :value="user.role"
                  :disabled="userBusy"
                  @change="setRole(user, ($event.target as HTMLSelectElement).value as 'admin' | 'viewer')"
                >
                  <option value="admin">管理员</option>
                  <option value="viewer">只读</option>
                </select>
              </td>
              <td class="tiny muted">{{ fmtTime(user.last_login) }}</td>
              <td class="tiny muted">{{ fmtTime(user.created_at) }}</td>
              <td class="row" style="justify-content: flex-end; gap: 4px">
                <button class="btn sm ghost" :disabled="userBusy" @click="resetPassword(user)">重置密码</button>
                <button
                  class="btn sm danger"
                  :disabled="userBusy || user.username === state.user?.username"
                  @click="removeUser(user)"
                >删除</button>
              </td>
            </tr>
            <tr v-if="!users.length">
              <td colspan="5" class="empty">还没有读取到用户</td>
            </tr>
          </tbody>
        </table>

        <div class="divider"></div>
        <div class="user-add">
          <div class="field">
            <label>新用户名</label>
            <input v-model="newUser.username" class="input mono" placeholder="spotter" autocomplete="off" />
          </div>
          <div class="field">
            <label>初始密码</label>
            <input v-model="newUser.password" class="input" type="password" autocomplete="new-password" placeholder="至少 4 位" />
          </div>
          <div class="field">
            <label>角色</label>
            <select v-model="newUser.role" class="input">
              <option value="viewer">只读（可查看，不能改数据）</option>
              <option value="admin">管理员（全部权限）</option>
            </select>
          </div>
          <button class="btn primary" :disabled="userBusy" @click="addUser">
            <i v-if="userBusy" class="spinner"></i>添加用户
          </button>
        </div>
        <div v-if="usersError" class="alert" style="margin-top: 10px">{{ usersError }}</div>
      </div>
    </section>
    <section class="card">
      <div class="card-head">
        数据源

      </div>
      <div class="card-body">
        <div class="provider-grid">
          <div
            v-for="p in providers"
            :key="p.id"
            class="provider"
            :class="{ off: !draft.providers[p.id]?.enabled }"
          >
            <div class="provider-head">
              <label class="switch" @change="markDirty">
                <input v-model="draft.providers[p.id].enabled" type="checkbox" />
                <span class="track"></span>
              </label>
              <div>
                <b>{{ p.label }}</b>
                <div class="row tiny" style="gap: 6px; margin-top: 2px">
                  <span class="chip">{{ p.capability }}</span>
                  <span class="chip" v-if="p.requires_key">需 Key</span>
                  <span class="toggle-pill" :class="{ on: draft.providers[p.id]?.enabled }">
                    {{ draft.providers[p.id]?.enabled ? '启用' : '停用' }}
                  </span>
                </div>
              </div>
              <button class="btn sm" style="margin-left: auto" :disabled="testing[p.id] === 'loading'" @click="test(p.id)">
                {{ testing[p.id] === 'loading' ? '测试中' : '测试' }}
              </button>
            </div>

            <p class="hint">{{ p.hint }}</p>

            <div v-if="testing[p.id] && testing[p.id] !== 'loading'" class="tiny" :style="{
              color: (testing[p.id] as any).ok ? 'var(--ok)' : 'var(--danger)',
            }">
              {{ (testing[p.id] as any).ok ? '连通' : '失败' }} · {{ (testing[p.id] as any).ms }}ms ·
              {{ (testing[p.id] as any).message }}
            </div>

            <div class="row" style="gap: 8px">
              <div class="field" style="flex: 1">
                <label>优先级</label>
                <input v-model.number="draft.providers[p.id].priority" class="input" type="number" @input="markDirty" />
              </div>
              <div class="field" style="flex: 1">
                <label>超时（秒）</label>
                <input v-model.number="draft.providers[p.id].timeout" class="input" type="number" @input="markDirty" />
              </div>
            </div>

            <div v-for="f in p.fields" :key="f" class="field">
              <label>{{ LABELS[f] || f }}</label>
              <input
                v-model="draft.providers[p.id][f]"
                class="input"
                :type="f.includes('secret') || f.includes('key') ? 'password' : 'text'"
                :placeholder="f === 'proxy' ? 'https://r.jina.ai/' : ''"
                @input="markDirty"
              />
            </div>
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">地图底图</div>
      <div class="card-body stack">
        <div class="row" style="gap: 12px; flex-wrap: wrap">
          <div class="field" style="flex: 1 1 320px">
            <label>底图</label>
            <select v-model="draft.map.preset" class="select" @change="markDirty">
              <option v-for="p in state.presets" :key="p.id" :value="p.id">
                {{ p.label }}{{ p.needs_key ? '（需 Key）' : '' }}
              </option>
            </select>
          </div>
          <div v-if="keyField" class="field" style="flex: 1 1 240px">
            <label>天地图 Key</label>
            <input v-model="draft.map[keyField]" class="input" type="password" placeholder="在 tianditu.gov.cn 免费申请" @input="markDirty" />
          </div>
        </div>
        <p class="tiny muted" style="margin: 0">
          轨迹数据是 WGS-84。选 OSM / CARTO / Esri / 天地图时坐标原样绘制；选高德、腾讯会自动做 GCJ-02 纠偏。
          若在中国大陆公开部署，建议切换到天地图或高德等合规底图；OSM 适合自用与境外区域。
        </p>
        <div v-if="needKey && !draft.map[keyField || '']" class="alert warn">
          当前底图需要 Key，未填写时地图会空白。可先切回 OpenStreetMap。
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">通用</div>
      <div class="card-body">
        <div class="row" style="gap: 12px; flex-wrap: wrap">
          <div class="field" style="flex: 1 1 200px">
            <label>默认机场（三字码）</label>
            <input v-model="draft.general.default_airport" class="input mono" @input="markDirty" />
          </div>
          <div class="field" style="flex: 1 1 160px">
            <label>看板缓存（秒）</label>
            <input v-model.number="draft.general.board_ttl" class="input" type="number" @input="markDirty" />
          </div>
          <div class="field" style="flex: 1 1 240px">
            <label>关注航司（两位 IATA 码）</label>
            <input
              v-model="watchInput"
              class="input mono"
              placeholder="OZ, KE"
              @input="setWatch(watchInput)"
              @blur="checkWatch()"
            />
          </div>
          <div class="field" style="flex: 0 0 auto">
            <label>启用关注</label>
            <label class="switch">
              <input v-model="draft.general.watch_enabled" type="checkbox" @change="markDirty" />
              <span class="track"></span>
            </label>
          </div>
          <div class="field" style="flex: 1 1 160px">
            <label>空域半径（km）</label>
            <input v-model.number="draft.general.airspace_radius_km" class="input" type="number" @input="markDirty" />
          </div>
          <div class="field" style="flex: 1 1 160px">
            <label>空域自动刷新（秒，0=手动）</label>
            <input v-model.number="draft.general.airspace_refresh_s" class="input" type="number" @input="markDirty" />
          </div>
          <div class="field" style="flex: 1 1 160px">
            <label>单次最多返回</label>
            <input v-model.number="draft.general.max_board" class="input" type="number" @input="markDirty" />
          </div>
        </div>
        <div class="divider"></div>
        <div class="spread">
          <div class="tiny muted">
            数据目录 <span class="mono">{{ state.dataDir }}</span>
          </div>
          <div class="row">
            <button class="btn sm" @click="clearCache">清理缓存</button>
            <router-link to="/liveries" class="btn sm ghost">管理涂装库</router-link>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.account-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }
</style>
