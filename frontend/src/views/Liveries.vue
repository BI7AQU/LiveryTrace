<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { canWrite, loadSettings, notify } from '../store'
import type { Livery, LiveryImportResult } from '../types'
import PhotoThumb from '../components/PhotoThumb.vue'

const route = useRoute()
const rows = ref<Livery[]>([])
const q = ref('')
const loading = ref(false)
const saving = ref(false)
const showForm = ref(false)
const exporting = ref(false)

const fileInput = ref<HTMLInputElement | null>(null)
const importOpen = ref(false)
const importBusy = ref(false)
const importName = ref('')
const importItems = ref<unknown[]>([])
const importError = ref('')
const preview = ref<LiveryImportResult | null>(null)

const form = ref({
  reg: '',
  airline: '',
  aircraft: '',
  livery: '',
  notes: '',
  verified: true,
})

const filtered = computed(() => rows.value)

async function load() {
  loading.value = true
  try {
    const res = await api.liveries(q.value)
    rows.value = res.liveries as Livery[]
  } catch (err: any) {
    notify(err.message, 'error')
  } finally {
    loading.value = false
  }
}

function openForm(row?: Livery) {
  showForm.value = true
  if (row) {
    form.value = {
      reg: row.reg,
      airline: row.airline,
      aircraft: row.aircraft,
      livery: row.livery,
      notes: row.notes,
      verified: !!row.verified,
    }
  }
}

function resetForm() {
  form.value = { reg: '', airline: '', aircraft: '', livery: '', notes: '', verified: true }
}

async function save() {
  if (!form.value.reg.trim() || !form.value.livery.trim()) {
    notify('注册号与涂装名称必填', 'error')
    return
  }
  saving.value = true
  try {
    await api.saveLivery(form.value)
    notify(`已保存 ${form.value.reg.toUpperCase()}`)
    showForm.value = false
    resetForm()
    await load()
  } catch (err: any) {
    notify(err.message, 'error')
  } finally {
    saving.value = false
  }
}

async function remove(row: Livery) {
  if (!window.confirm(`从涂装库删除 ${row.reg}？`)) return
  try {
    await api.deleteLivery(row.reg)
    notify('已删除')
    await load()
  } catch (err: any) {
    notify(err.message, 'error')
  }
}

// ---------------------------------------------------------------- JSON I/O
async function exportJson() {
  exporting.value = true
  try {
    const { blob, filename } = await api.exportLiveries()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
    notify(`已导出 ${rows.value.length} 条到 ${filename}`)
  } catch (err: any) {
    notify(err.message || '导出失败', 'error')
  } finally {
    exporting.value = false
  }
}

function pickImport() {
  fileInput.value?.click()
}

function extractItems(parsed: unknown): unknown[] {
  if (Array.isArray(parsed)) return parsed
  const obj = parsed as any
  for (const key of ['items', 'liveries', 'data']) {
    if (Array.isArray(obj?.[key])) return obj[key]
  }
  throw new Error('JSON 里没有 items / liveries 数组')
}

async function onFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  importName.value = `${file.name} · ${(file.size / 1024).toFixed(1)} KB`
  importError.value = ''
  importItems.value = []
  preview.value = null
  importOpen.value = true
  try {
    const text = await file.text()
    importItems.value = extractItems(JSON.parse(text))
    if (!importItems.value.length) throw new Error('文件里没有条目')
    await runPreview('merge')
  } catch (err: any) {
    importError.value = err.message || '文件解析失败'
  }
}

async function runPreview(mode: 'merge' | 'replace') {
  importBusy.value = true
  importError.value = ''
  try {
    preview.value = await api.importLiveries({
      items: importItems.value,
      mode,
      dry_run: true,
    })
  } catch (err: any) {
    importError.value = err.message || '预览失败'
  } finally {
    importBusy.value = false
  }
}

async function doImport(mode: 'merge' | 'replace') {
  if (mode === 'replace') {
    const ok = window.confirm(
      `覆盖导入会先清空现有 ${rows.value.length} 条涂装记录，再写入文件中的 ${importItems.value.length} 条。继续？`,
    )
    if (!ok) return
  }
  importBusy.value = true
  try {
    const result = await api.importLiveries({ items: importItems.value, mode })
    notify(
      `导入完成：新增 ${result.added} · 更新 ${result.updated}` +
        (result.removed ? ` · 清空 ${result.removed}` : '') +
        (result.skipped ? ` · 跳过 ${result.skipped}` : ''),
    )
    importOpen.value = false
    importItems.value = []
    preview.value = null
    await load()
  } catch (err: any) {
    importError.value = err.message || '导入失败'
  } finally {
    importBusy.value = false
  }
}

onMounted(async () => {
  await loadSettings()
  const reg = (route.query.reg as string) || ''
  await load()
  if (reg) {
    const existing = rows.value.find((r) => r.reg === reg.toUpperCase())
    if (existing) openForm(existing)
    else {
      resetForm()
      form.value.reg = reg.toUpperCase()
      form.value.airline = (route.query.airline as string) || ''
      form.value.aircraft = (route.query.aircraft as string) || ''
      showForm.value = true
    }
  }
})
</script>

<template>
  <div class="page stack" style="gap: 16px">
    <div class="spread lib-head">
      <div class="lib-intro">
        <h1 class="page-title">涂装库</h1>
        <div class="muted tiny">
          预测的根基：{{ rows.length }} 条已登记注册号。看到新彩绘随时补录，之后该机再出现时看板会自动标红。
        </div>
      </div>
      <div class="row lib-actions">
        <input v-model="q" class="input lib-search" style="width: 220px" placeholder="注册号 / 涂装 / 航司" @keyup.enter="load" />
        <button class="btn" @click="load">搜索</button>
        <button class="btn" :disabled="exporting" @click="exportJson">
          <i v-if="exporting" class="spinner"></i>导出 JSON
        </button>
        <button v-if="canWrite()" class="btn" @click="pickImport">导入 JSON</button>
        <button v-if="canWrite()" class="btn primary" @click="resetForm(); showForm = true">新增涂装</button>
        <input ref="fileInput" type="file" accept=".json,application/json" hidden @change="onFile" />
      </div>
    </div>

    <section class="card">
      <table class="data">
        <thead>
          <tr>
            <th style="width: 70px">照片</th>
            <th style="width: 110px">注册号</th>
            <th>涂装</th>
            <th style="width: 180px">机型 / 航司</th>
            <th style="width: 120px">更新时间</th>
            <th style="width: 170px"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.reg">
            <td><PhotoThumb :reg="row.reg" width="58px" height="40px" :interactive="false" /></td>
            <td class="mono"><b>{{ row.reg }}</b></td>
            <td>
              <div>{{ row.livery }}</div>
              <div class="tiny muted">{{ row.notes }}</div>
            </td>
            <td class="tiny">
              <template v-if="row.aircraft || row.airline">
                <div>{{ row.aircraft || row.airline }}</div>
                <div v-if="row.aircraft && row.airline" class="muted">{{ row.airline }}</div>
              </template>
            </td>
            <td class="tiny muted">{{ row.updated }}</td>
            <td class="row" style="justify-content: flex-end; gap: 8px">
              <template v-if="canWrite()">
                <button class="btn sm ghost" @click="openForm(row)">编辑</button>
                <button class="btn sm danger" @click="remove(row)">删除</button>
              </template>
              <span v-else class="tiny muted">只读</span>
            </td>
          </tr>
          <tr v-if="!filtered.length && !loading">
            <td colspan="6" class="empty lib-empty">还没有记录</td>
          </tr>
        </tbody>
      </table>
    </section>

    <div v-if="showForm" class="overlay" @click.self="showForm = false">
      <div class="sheet">
        <div class="spread" style="margin-bottom: 14px">
          <b style="font-size: 15px">{{ form.reg ? '编辑涂装' : '新增涂装' }}</b>
          <button class="btn sm ghost" @click="showForm = false">关闭</button>
        </div>
        <div class="stack">
          <div class="row" style="gap: 10px; align-items: flex-start">
            <PhotoThumb :reg="form.reg" width="104px" height="70px" :interactive="false" />
            <div class="field" style="flex: 1">
              <label>注册号</label>
              <input v-model="form.reg" class="input mono" placeholder="B-2006" />
            </div>
          </div>
          <div class="field">
            <label>涂装名称</label>
            <input v-model="form.livery" class="input" placeholder="Love China / 爱中国" />
          </div>
          <div class="row" style="gap: 10px">
            <div class="field" style="flex: 1">
              <label>航司</label>
              <input v-model="form.airline" class="input" placeholder="中国国际航空" />
            </div>
            <div class="field" style="flex: 1">
              <label>机型</label>
              <input v-model="form.aircraft" class="input" placeholder="Boeing 777-300ER" />
            </div>
          </div>
          <div class="field">
            <label>备注（核实来源、照片日期等）</label>
            <textarea v-model="form.notes" class="textarea" rows="3" placeholder="2026-08-16 照片核实，机腹红色涂装" />
          </div>
          <label class="switch">
            <input v-model="form.verified" type="checkbox" />
            <span class="track"></span>
            已用照片核实
          </label>
          <button class="btn primary" :disabled="saving" @click="save">
            <i v-if="saving" class="spinner"></i>{{ saving ? '保存中' : '保存' }}
          </button>
          <p class="tiny muted" style="margin: 0">
            保存后，该注册号出现在任何机场的时刻表里都会被判为「确认彩绘」。
          </p>
        </div>
      </div>
    </div>

    <div v-if="importOpen" class="overlay" @click.self="importOpen = false">
      <div class="sheet">
        <div class="spread" style="margin-bottom: 12px">
          <b style="font-size: 15px">导入涂装库 JSON</b>
          <button class="btn sm ghost" @click="importOpen = false">关闭</button>
        </div>
        <div class="stack" style="gap: 12px">
          <div class="tiny muted">{{ importName }}</div>

          <p v-if="importError" class="import-error">{{ importError }}</p>

          <div v-if="importBusy && !preview" class="row tiny muted">
            <i class="spinner dark"></i>正在检查文件…
          </div>

          <div v-if="preview" class="import-preview">
            <div class="row" style="gap: 18px; flex-wrap: wrap">
              <span>文件 <b>{{ preview.received }}</b> 条</span>
              <span class="ok">新增 <b>{{ preview.added }}</b></span>
              <span class="warn">更新 <b>{{ preview.updated }}</b></span>
              <span v-if="preview.duplicates">重复 <b>{{ preview.duplicates }}</b></span>
              <span v-if="preview.skipped" class="bad">跳过 <b>{{ preview.skipped }}</b></span>
            </div>
            <p v-if="preview.skipped" class="tiny muted" style="margin: 8px 0 0">
              跳过原因（最多 20 条）：{{ preview.errors.join('；') }}
            </p>
            <p class="tiny muted" style="margin: 8px 0 0">
              当前库中共 {{ preview.total }} 条。合并导入只新增和覆盖同注册号；覆盖导入会先清空整库。
            </p>
          </div>

          <div class="stack" style="gap: 8px">
            <button class="btn primary" :disabled="importBusy || !importItems.length" @click="doImport('merge')">
              <i v-if="importBusy" class="spinner"></i>合并导入
            </button>
            <button class="btn danger" :disabled="importBusy || !importItems.length" @click="doImport('replace')">
              覆盖导入（清空现有）
            </button>
            <p class="tiny muted" style="margin: 0">
              字段：reg / airline / aircraft / livery / notes / verified；也可直接喂导出的文件。
            </p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 标题块与操作区：空间不够时让操作区换行，别把说明文字挤成一条窄柱 */
.lib-intro { flex: 1 1 260px; min-width: 0; }
.lib-actions { flex-wrap: wrap; justify-content: flex-end; }

/* ---- 竖屏：表头标题被压成一列、表格被挤到换行，改成卡片式 ---- */
@media (orientation: portrait) and (max-width: 900px) {
  .lib-head { flex-direction: column; align-items: stretch; gap: 6px; }
  .lib-intro { min-width: 0; flex: 0 0 auto; }
  .lib-intro .muted { display: none; }
  .lib-head .page-title { white-space: nowrap; margin: 0; }
  .lib-actions { flex-wrap: wrap; gap: 6px; }
  .lib-actions .lib-search { flex: 1 1 100%; width: 100% !important; }
  .lib-actions .btn { flex: 0 1 auto; justify-content: center; padding: 6px 10px; font-size: 12px; }

  table.data { display: block; }
  table.data thead { display: none; }
  table.data tbody { display: block; }
  table.data tr {
    display: grid;
    grid-template-columns: 58px minmax(0, 1fr) auto;
    grid-template-areas:
      "photo reg  actions"
      "paint paint paint"
      "meta  meta date";
    gap: 6px 10px;
    padding: 10px 12px;
    border-bottom: 1px solid var(--line);
  }
  table.data tr:last-child { border-bottom: 0; }
  table.data td { display: block; padding: 0; border: 0; }
  table.data td:nth-child(1) { grid-area: photo; }
  table.data td:nth-child(2) { grid-area: reg; align-self: center; word-break: break-all; }
  table.data td:nth-child(3) { grid-area: paint; word-break: break-word; }
  table.data td:nth-child(3) .muted { display: none; }
  table.data td:nth-child(4) { grid-area: meta; }
  table.data td:nth-child(5) { grid-area: date; text-align: right; }
  table.data td:nth-child(6) { grid-area: actions; align-self: start; }
  table.data td:nth-child(6) .btn { padding: 3px 8px; font-size: 11.5px; }
  table.data td.lib-empty { grid-area: 1 / 1 / -1 / -1; text-align: center; }
}

/* 平板竖屏：卡片两列排，避免一行太长显得空 */
@media (orientation: portrait) and (min-width: 641px) and (max-width: 900px) {
  table.data tbody { display: grid; grid-template-columns: 1fr 1fr; }
  table.data tr { border-right: 1px solid var(--line); }
  table.data tr:nth-child(2n) { border-right: 0; }
}
.page-title { font-size: 20px; font-weight: 600; margin: 0 0 2px; }
.overlay {
  position: fixed; inset: 0; background: rgba(16, 24, 40, 0.35);
  display: grid; place-items: center; z-index: 2000; padding: 24px;
}
.sheet {
  width: min(460px, 100%); background: #fff; border-radius: 0;
  padding: 20px; box-shadow: 0 20px 50px rgba(16, 24, 40, 0.25);
}
.import-preview {
  border: 1px solid var(--line); border-radius: 0;
  padding: 12px 14px; background: var(--panel-2, #f8fafc);
  font-size: 12.5px;
}
.import-preview .ok b { color: #16794a; }
.import-preview .warn b { color: #a86300; }
.import-preview .bad b { color: #c0362c; }
.import-error {
  margin: 0; padding: 9px 12px; border-radius: 0;
  background: #fdf2f1; color: #b3261e; font-size: 12.5px;
}
</style>
