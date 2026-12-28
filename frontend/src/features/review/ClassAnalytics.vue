<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Actor } from '../platform'
import { assistantFailure, classSummary, weeklyReport } from './api'

const props = defineProps<{ actor: Actor }>()
const classes = computed(() => props.actor.classes.filter(c => c.relation === 'teacher'))
const admin = props.actor.role_id === 'admin'
const requestedId = ref('')
const id = ref(admin ? '' : classes.value[0]?.class_id || '')
const days = ref(7)
const busy = ref(false)
const reporting = ref(false)
const error = ref('')
const reportError = ref('')
const snapshot = ref<Awaited<ReturnType<typeof classSummary>>>()
const report = ref<Awaited<ReturnType<typeof weeklyReport>>>()
const percent = (rate: number | null) => rate == null ? '暂无数据' : (rate * 100).toLocaleString('zh-CN', { maximumFractionDigits: 1 }) + '%'
const revision = ref(0)
const until = ref(new Date())
let controller: AbortController

function reload() {
  if (admin && requestedId.value !== id.value) id.value = requestedId.value
  else revision.value++
}

watch([id, days, revision], async ([selected, span], _, cleanup) => {
  controller = new AbortController()
  const { signal } = controller
  cleanup(() => controller.abort())
  snapshot.value = undefined
  report.value = undefined
  error.value = reportError.value = ''
  busy.value = reporting.value = false
  if (!selected) return
  until.value = new Date()
  const from = new Date(until.value.getTime() - span * 86400000)
  busy.value = true
  try {
    const data = await classSummary(selected, from, until.value, signal)
    if (data.class_id !== selected) throw new Error('返回的班级与选择不一致。')
    if (!signal.aborted) snapshot.value = data
  } catch (e) {
    if (!signal.aborted) error.value = assistantFailure(e, '学情读取失败。')
  } finally {
    if (!signal.aborted) busy.value = false
  }
}, { immediate: true })

async function generate() {
  const { signal } = controller
  const from = new Date(until.value.getTime() - 7 * 86400000)
  reporting.value = true
  reportError.value = ''
  try {
    const data = await weeklyReport(id.value, from, until.value, signal)
    if (data.class_id !== id.value) throw new Error('班级不一致，请刷新数据。')
    if (!signal.aborted) report.value = data
  } catch (e) {
    if (!signal.aborted) reportError.value = assistantFailure(e, '生成周报失败。')
  } finally {
    if (!signal.aborted) reporting.value = false
  }
}
</script>

<template>
  <section class="study-card">
    <h2>班级学情</h2>
    <p v-if="!admin && !classes.length">暂无任教班级。</p>
    <template v-else>
      <form class="study-controls" @submit.prevent="reload">
        <label>班级
          <input v-if="admin" id="stats-class" v-model.trim="requestedId" placeholder="输入班级编号" @input="id = ''" required/>
          <select v-else id="stats-class" v-model="id">
            <option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{ c.class_id }}</option>
          </select>
        </label>
        <label>统计区间
          <select v-model="days"><option :value="7">近 7 天</option><option :value="30">近 30 天</option></select>
        </label>
        <button class="mv-btn" :disabled="busy || !(admin ? requestedId : id)">刷新数据</button>
        <button v-if="snapshot && !report" type="button" class="mv-btn primary" :disabled="reporting" @click="generate">
          {{ reporting ? '正在生成…' : '生成近 7 天周报' }}
        </button>
      </form>
      <p v-if="busy" role="status">正在读取班级学情…</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <template v-else-if="snapshot">
        <div v-if="report" class="weekly" role="status">
          <h3>{{ report.class_id }} 班 · 近 7 天周报</h3>
          <p>{{ report.summary }} 实验运行成功率：{{ percent(report.metrics.run_success_rate) }}</p>
          <ul><li v-for="tip in report.suggestions" :key="tip">{{ tip }}</li></ul>
        </div>
        <p v-else-if="reportError" role="alert">{{ reportError }}</p>
        <div class="study-columns">
          <div class="study-metric">实验任务完成率 <strong>{{ percent(snapshot.completion_rate) }}</strong>
            已交 {{ snapshot.submitted_pairs }} / 应交 {{ snapshot.assigned_pairs }}
          </div>
          <div class="study-metric">运行成功率 <strong>{{ percent(snapshot.run_success_rate) }}</strong>仅统计已结束的运行</div>
          <div>
            <h3>高频问题</h3>
            <ul v-if="snapshot.top_topics.length">
              <li v-for="row in snapshot.top_topics" :key="row.topic">{{ row.topic }} · {{ row.count }} 次</li>
            </ul>
            <p v-else>暂无数据</p>
          </div>
          <div v-if="snapshot.scores?.length">
            <h3>成绩分布</h3>
            <div v-for="row in snapshot.scores" :key="row.band" class="band">
              <span>{{ row.band }} 分</span>
              <progress :value="row.count" :max="snapshot.submitted_pairs || 1" :aria-label="row.band + ' 分'" />
              <span>{{ row.count }} 份</span>
            </div>
          </div>
        </div>
        <p>数据截至 {{ new Date(snapshot.as_of).toLocaleString('zh-CN') }}</p>
      </template>
      <p v-else>请输入要查询的班级编号。</p>
    </template>
  </section>
</template>
<style scoped>
.weekly { margin:18px 0; background:#f0faf6; border-left:3px solid #19815d; padding:16px 20px; border-radius:6px; }
.weekly p, .weekly ul { color:#255547; margin:4px 0; }
ul { padding-left:20px; font-size:14px; }
.band { display:grid; grid-template-columns:84px 1fr 50px; gap:10px; font-size:13px; align-items:center; margin-top:7px; }
progress { width:100%; accent-color:var(--accent); }
</style>
