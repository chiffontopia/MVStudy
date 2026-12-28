<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { caseFilters, readMaterial } from '../cases'
import { currentActor } from '../platform'
import {
  fetchInput, fetchOutput, getRun, listAlgorithms, registerLocalImage, submitRun,
  type Algorithm, type Catalog, type ParamValue, type Run,
} from './api'

const route = useRoute()
const caseId = computed(() => String(route.params.caseId ?? ''))
const version = computed(() => Number(route.params.version))
const detailPath = computed(() => ({
  name: 'case-detail',
  params: { caseId: caseId.value, version: version.value },
  query: caseFilters(route.query),
}))
const userId = computed(() => currentActor.value?.user_id)
const canRun = computed(() => currentActor.value?.permissions.includes('run.create'))
const catalog = ref<Catalog>({ items: [] })
const catalogLoading = ref(true)
const selectedId = ref('')
const keyOf = (item: Algorithm) => `${item.algorithm_id}:${item.algorithm_version}`
const selected = computed(() => catalog.value.items.find(item => keyOf(item) === selectedId.value))
const rules = computed(() => selected.value?.input_schema.properties.params.properties ?? {})
const names: Record<string, string> = { low: '低阈值', high: '高阈值' }
const choices: Record<string, string> = {
  x: '水平方向', y: '垂直方向', both: '两个方向',
  erode: '腐蚀', dilate: '膨胀', open: '开运算', close: '闭运算',
  load: '上料', inspect: '检测', sort: '分拣', detect: '识别', locate: '定位', harvest: '采摘',
}
const params = ref<Record<string, ParamValue>>({})
const image = ref<File | null>(null)
const fileId = ref('')
const preview = ref('')
const run = ref<Run | null>(null)
const resultBlob = ref('')
const busy = ref(false)
const error = ref('')
const retryId = ref('')
const statusText = computed(() => {
  const labels = { queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败' }
  return run.value ? labels[run.value.status] : busy.value ? '连接中' : '未开始'
})
let timer: number | undefined
let context = 0

function clearRun() {
  context++
  window.clearTimeout(timer)
  busy.value = false
  run.value = null
  error.value = ''
  retryId.value = ''
  if (resultBlob.value) URL.revokeObjectURL(resultBlob.value)
  resultBlob.value = ''
}

function setImage(file: File | null) {
  clearRun()
  if (preview.value) URL.revokeObjectURL(preview.value)
  image.value = file
  fileId.value = ''
  preview.value = file ? URL.createObjectURL(file) : ''
}

function choose(id: string) {
  selectedId.value = id
  params.value = Object.fromEntries(Object.entries(rules.value).map(([name, rule]) => [
    name, rule.default ?? (rule.type === 'boolean' ? false : ''),
  ]))
}

// 同一历史条目刷新或返回时，只按原账号恢复编号与表单，状态和图片始终重新授权取回。
const scope = computed(() => `${userId.value}:${caseId.value}:${version.value}`)
watch([scope, () => route.query.sample], async () => {
  setImage(null)
  const active = context
  catalog.value = { items: [] }
  selectedId.value = ''
  catalogLoading.value = true
  try {
    if (!caseId.value || !Number.isInteger(version.value) || version.value < 1) {
      throw new Error('请从案例详情页的「启动实验」进入。')
    }
    const data = await listAlgorithms(caseId.value, version.value)
    if (active !== context) return
    catalog.value = data
    catalogLoading.value = false
    const previous = window.history.state?.experiment
    if (previous?.scope === scope.value) {
      choose(previous.algorithm)
      if (selected.value) params.value = previous.params
      void poll(previous.runId, context)
      if (previous.fileId) {
        const original = await fetchInput(previous.fileId)
        if (active !== context) return
        fileId.value = previous.fileId
        preview.value = URL.createObjectURL(original)
      }
    } else if (data.items[0]) {
      choose(keyOf(data.items[0]))
      const sample = route.query.sample
      if (canRun.value && typeof sample === 'string' && sample) {
        const material = await readMaterial(caseId.value, version.value, sample)
        if (active !== context || !material.png_base64) return
        // C1 授权阅读，提交时仍走原有 F1 上传，不能借用教师的文件编号。
        const bytes = Uint8Array.from(atob(material.png_base64), c => c.charCodeAt(0))
        setImage(new File([bytes], 'sample.png', { type: 'image/png' }))
      }
    }
  } catch (e) {
    if (active === context) error.value = e instanceof Error ? e.message : '无法加载算法目录'
  } finally {
    if (active === context) catalogLoading.value = false
  }
}, { immediate: true })

onUnmounted(() => setImage(null))

function onAlgorithm(event: Event) {
  clearRun()
  choose((event.target as HTMLSelectElement).value)
}

function onFile(event: Event) {
  setImage((event.target as HTMLInputElement).files?.[0] ?? null)
}

async function start() {
  const algorithm = selected.value
  if (busy.value || !canRun.value || !algorithm || !(image.value || fileId.value)) return
  clearRun()
  const active = context
  const requested = { ...params.value }
  busy.value = true
  try {
    if (!fileId.value && image.value) {
      const uploaded = await registerLocalImage(image.value)
      if (active !== context) return
      fileId.value = uploaded.file_id
    }
    const { run_id } = await submitRun({
      case_id: caseId.value, version: version.value,
      algorithm_id: algorithm.algorithm_id, algorithm_version: algorithm.algorithm_version,
      input_file_id: fileId.value, params: requested,
    })
    if (active !== context) return
    run.value = { run_id, status: 'queued', outputs: [], elapsed_ms: null, error: null }
    const experiment = {
      scope: scope.value, algorithm: selectedId.value, runId: run_id, fileId: fileId.value, params: requested,
    }
    window.history.replaceState({ ...window.history.state, experiment }, '')
    void poll(run_id, active)
  } catch (e) {
    if (active !== context) return
    error.value = e instanceof Error ? e.message : '提交失败'
    busy.value = false
  }
}

async function poll(runId: string, active: number) {
  error.value = ''
  retryId.value = ''
  busy.value = true
  try {
    const latest = await getRun(runId)
    if (active !== context) return
    run.value = latest
    if (latest.status === 'queued' || latest.status === 'running') {
      timer = window.setTimeout(() => poll(runId, active), 650)
      return
    }
    if (latest.status === 'succeeded' && latest.outputs[0]) {
      const blob = await fetchOutput(runId, latest.outputs[0].file_id)
      if (active !== context) return
      resultBlob.value = URL.createObjectURL(blob)
    }
  } catch (e) {
    if (active !== context) return
    retryId.value = runId
    error.value = e instanceof Error ? e.message : '查询状态失败'
  }
  busy.value = false
}
</script>

<template>
  <main class="mv-page">
    <RouterLink class="back" :to="detailPath">← 返回案例详情</RouterLink>
    <header>
      <h1>在线实验</h1>
      <span class="case">{{ caseId }} · 第 {{ version }} 版</span>
    </header>

    <div v-if="error" class="notice error" role="alert">
      {{ error }}
      <button v-if="retryId" type="button" @click="poll(retryId, context)">重新查询</button>
    </div>
    <p v-if="catalogLoading">正在加载算法…</p>
    <p v-else-if="!error && !catalog.items.length && !catalog.unavailable?.length" class="notice">
      这个版本没有绑定可运行的算法。
    </p>
    <p v-if="catalog.unavailable?.length" class="notice">
      暂未部署：{{ catalog.unavailable.map(a => a.name).join('、') }}。
    </p>
    <p v-if="catalog.items.length && !canRun" class="notice">当前账号没有运行实验的权限，请联系教师。</p>

    <div v-if="(catalog.items.length && canRun) || run" :class="{ grid: catalog.items.length && canRun }">
      <form v-if="catalog.items.length && canRun" class="mv-card" @submit.prevent="start">
        <h2>输入图片</h2>
        <label class="drop">
          <input type="file" accept="image/png,image/jpeg" aria-label="选择图片" :disabled="busy" @change="onFile" />
          <template v-if="preview">
            <img :src="preview" alt="输入预览" />
            <small>点击图片可更换</small>
          </template>
          <template v-else>
            <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor"
                 stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>
            </svg>
            <strong>选择图片</strong>
            <small>PNG 或 JPEG · 单边不超过 4096 像素</small>
          </template>
        </label>
        <label class="field">
          <span>算法</span>
          <select :value="selectedId" :disabled="busy" @change="onAlgorithm">
            <option v-if="!selected" :value="selectedId" disabled>上次运行的版本暂不可用</option>
            <option v-for="a in catalog.items" :key="keyOf(a)" :value="keyOf(a)">
              {{ a.name }} · v{{ a.algorithm_version }}
            </option>
          </select>
        </label>
        <label v-for="(rule, name) in rules" :key="name" :class="['field', { toggle: rule.type === 'boolean' }]">
          <span>
            {{ rule.description || names[name] || name }}
            <small v-if="rule.minimum != null">{{ rule.minimum }} – {{ rule.maximum }}</small>
          </span>
          <input v-if="rule.type === 'boolean'" v-model="params[name]" type="checkbox" :disabled="busy" />
          <select v-else-if="rule.enum" v-model="params[name]" :disabled="busy">
            <option v-for="value in rule.enum" :key="value" :value="value">{{ choices[value] || value }}</option>
          </select>
          <input v-else-if="rule.type === 'string'" v-model="params[name]" type="text"
                 :minlength="rule.minLength" :maxlength="rule.maxLength" :disabled="busy" required />
          <input v-else v-model.number="params[name]" type="number" :min="rule.minimum" :max="rule.maximum"
                 :step="rule.type === 'integer' ? 1 : 'any'" :disabled="busy" required />
        </label>
        <button class="mv-btn primary" :disabled="busy || !preview || !selected">
          {{ busy ? (run ? statusText + '…' : '连接中…') : '运行算法' }}
        </button>
      </form>

      <section class="mv-card results">
        <div class="result-title">
          <h2>实验结果</h2>
          <span :class="['status', run?.status]" role="status">{{ statusText }}</span>
        </div>
        <div v-if="resultBlob && run" class="result">
          <figure v-if="preview"><img :src="preview" alt="原图" /><figcaption>原始图像</figcaption></figure>
          <figure>
            <img :src="resultBlob" alt="结果" />
            <figcaption>{{ run.outputs[0]?.label }}</figcaption>
          </figure>
        </div>
        <div v-else-if="run?.error" class="notice error" role="alert">{{ run.error.message }}</div>
        <div v-else-if="!retryId" class="empty">
          <template v-if="run?.status === 'queued'">已加入队列，等待执行。刷新页面可继续查看。</template>
          <template v-else-if="busy">{{ run ? '正在处理图片…' : '正在连接实验服务…' }}</template>
          <template v-else>选择图片并运行算法后，结果会显示在这里。</template>
        </div>
        <div v-if="run" class="meta">
          <div>
            <div v-if="run.elapsed_ms != null">耗时 {{ (run.elapsed_ms / 1000).toFixed(2) }} 秒</div>
            运行编号 <code>{{ run.run_id }}</code>
          </div>
          <a v-if="resultBlob" :href="resultBlob" :download="`${run.run_id}.png`">下载结果</a>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
a, button { color: var(--accent); font: inherit; font-weight: 600; cursor: pointer; }
a { text-underline-offset: 3px; }
.back { font-size: 14px; text-decoration: none; }
.back:hover { text-decoration: underline; }
header, .result-title, .meta { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
header { margin: 10px 0 20px; }
h1, h2, figure { margin: 0; }
h2 { font-size: 17px; }
.case, .meta, small, figcaption, .empty { color: #586b81; }
.case { font-size: 14px; overflow-wrap: anywhere; }
.grid { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 20px; align-items: start; }
.drop { position: relative; display: grid; place-items: center; align-content: center; gap: 8px; margin-top: 14px; padding: 10px;
  border: 1px dashed #91adcf; border-radius: 10px; min-height: 156px; background: #f7faff; color: var(--accent); font-size: 14px; }
.drop:focus-within { outline: 2px solid #2563eb; outline-offset: 3px; }
.drop input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
.drop img { width: 100%; height: 156px; object-fit: contain; border-radius: 9px; }
img { image-rendering: pixelated; }
.field { display: grid; gap: 6px; margin: 16px 0; font-size: 14px; }
.field > span, .result-title, .meta, .toggle { display: flex; justify-content: space-between; align-items: center; }
.field small { font-size: 13px; }
.field input, .field select { min-width: 0; padding: 9px; font: inherit; color: inherit; background: white;
  border: 1px solid #cbd6e4; border-radius: 7px; }
.toggle input { width: 18px; height: 18px; accent-color: #2563eb; }
.notice button { border: 0; background: none; }
.primary { width: 100%; }
.primary:disabled { background: #e5ebf4; color: #566c8b; cursor: not-allowed; }
.status { padding: 5px 12px; border-radius: 16px; font-size: 13px; background: #eef2f7; color: #50617a; }
.queued, .running { background: #e8effe; color: #2053ac; }
.succeeded { background: #e8f6ee; color: #156f42; }
.failed, .notice.error { background: #fff0ef; color: #ae2424; }
.result { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 22px; }
figure { flex: 1 1 200px; min-width: 0; }
figcaption { margin-top: 8px; font-size: 14px; text-align: center; }
.result img { display: block; width: 100%; height: 280px; object-fit: contain; background: #f5f7fa; border-radius: 8px; }
.empty { min-height: 270px; padding: 16px; display: grid; place-items: center; text-align: center; font-size: 14px; }
.notice { padding: 12px 14px; border-radius: 8px; font-size: 14px; margin: 12px 0; background: #fff5df; color: #8a480f; }
.meta { margin-top: 22px; border-top: 1px solid #e4eaf2; padding-top: 16px; font-size: 13px; line-height: 1.8; overflow-wrap: anywhere; }
.meta a { font-size: 14px; }
@media (max-width: 850px) {
  .grid { grid-template-columns: minmax(0, 1fr); }
  .empty { min-height: 120px; }
  .result img { height: 210px; }
}
</style>
