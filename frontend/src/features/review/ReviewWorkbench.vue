<script setup lang="ts">
import { computed, inject, reactive, ref, watch } from 'vue'
import { RouterLink, routeLocationKey, type LocationQueryRaw } from 'vue-router'
import { currentActor } from '../platform'
import SubmissionDiff from './SubmissionDiff.vue'
import ReviewSubmissionPicker from './ReviewSubmissionPicker.vue'
import { fetchReview, reviewSource, reviewSubmission, type Review, type ReviewLanguage, type SubmissionTarget } from './api'

const props = defineProps<{ authenticated?: boolean; embedded?: boolean }>()
const route = inject(routeLocationKey, null)
const baseQuery = computed<LocationQueryRaw>(() => props.embedded
  ? { tab: 'review', chat: route?.query.chat }
  : {})
const hasSelection = computed(() => props.authenticated && route &&
  ('submission_id' in route.query || 'file_id' in route.query))
const mayReview = computed(() => currentActor.value?.role_id === 'teacher' &&
  currentActor.value.permissions.includes('grade.write'))
const target = computed<SubmissionTarget | null>(previous => {
  if (!hasSelection.value || !route || !mayReview.value) return null
  const { submission_id, file_id } = route.query
  if (typeof submission_id !== 'string' || typeof file_id !== 'string') return null
  if (![submission_id, file_id].every(id => /^[A-Za-z0-9_-]+$/.test(id))) return null
  if (previous?.submission_id === submission_id && previous.file_id === file_id) return previous
  return { submission_id, file_id }
})
const lookupId = ref('')
const editor = ref<HTMLTextAreaElement | null>(null)
const language = ref<ReviewLanguage>('python')
const languageDetails = {
  python: { filename: 'submission.py', checks: '括号 · 语法 · 未定义名称 · 裸 except' },
  c: { filename: 'submission.c', checks: '语法 · 括号或分号缺失 · 超长行' },
  java: { filename: 'Submission.java', checks: '语法 · 括号或分号缺失 · 超长行' },
}
const drafts = reactive<Record<ReviewLanguage, string>>({
  python: 'def binarize(pixel):\n    return 255 if pixel >= threshold else 0\n',
  c: 'int main(void) {\n    return 0\n}\n',
  java: 'class Submission {\n    int threshold = 128\n}\n',
})
const details = computed(() => languageDetails[language.value])
const source = computed({
  get: () => drafts[language.value],
  set: (value: string) => { drafts[language.value] = value },
})
const loading = ref(false)
const error = ref('')
type ReviewedCode = { source: string; language: ReviewLanguage }
const displayedReview = ref<{ report: Review; code: ReviewedCode | null } | null>(null)
const result = computed(() => displayedReview.value?.report ?? null)
const reviewedCode = computed(() => displayedReview.value?.code ?? null)
const isStale = computed(() => {
  const code = reviewedCode.value
  return code !== null && (code.source !== source.value || code.language !== language.value)
})
const editorLines = computed(() => source.value.split('\n'))
const count = computed(() => result.value?.findings.length ?? 0)
const copyFeedback = ref('')
const copying = ref(false)

async function copyReviewId() {
  const report = result.value
  if (!report || isStale.value || copying.value) return
  copying.value = true
  copyFeedback.value = ''
  try {
    await navigator.clipboard.writeText(report.review_id)
    if (result.value === report) copyFeedback.value = '已复制评审编号'
  } catch {
    if (result.value === report) copyFeedback.value = '无法自动复制，请选中编号后手动复制。'
  } finally {
    if (result.value === report) copying.value = false
  }
}

watch(target, () => {
  displayedReview.value = null
  error.value = ''
  loading.value = false
})

async function loadResult(action: () => Promise<Review>, code: ReviewedCode | null = null) {
  if (loading.value) return
  const selected = target.value
  loading.value = true
  error.value = ''
  displayedReview.value = null
  copying.value = false
  copyFeedback.value = ''
  try {
    const report = await action()
    if (selected === target.value) displayedReview.value = { report, code }
  } catch (e) {
    if (selected === target.value) error.value = e instanceof Error ? e.message : '无法连接评审服务'
  } finally {
    if (selected === target.value) loading.value = false
  }
}

function review() {
  const selected = target.value
  if (selected) return void loadResult(() => reviewSubmission(selected))
  const code = { source: source.value, language: language.value }
  void loadResult(() => reviewSource(code.source, props.authenticated, code.language), code)
}

function clearError() {
  error.value = ''
}

function canLocateLine(line: number) {
  return reviewedCode.value !== null && !isStale.value
    && Number.isInteger(line) && line >= 1 && line <= editorLines.value.length
}

function lineLabel(start: number, end = start) {
  return end > start ? '第 ' + start + '–' + end + ' 行' : '第 ' + start + ' 行'
}

function locateLine(line: number) {
  const input = editor.value
  if (!input || !canLocateLine(line)) return
  const lines = editorLines.value
  let start = 0
  for (let i = 0; i < line - 1; i++) start += lines[i].length + 1

  input.focus({ preventScroll: true })
  input.setSelectionRange(start, start + lines[line - 1].length)
  // The editor does not wrap code, so each source line occupies one visual row.
  const style = getComputedStyle(input)
  const rowTop = parseFloat(style.paddingTop) + (line - 1) * parseFloat(style.lineHeight)
  input.scrollTop = Math.max(0, rowTop - input.clientHeight / 3)
  input.scrollLeft = 0
  input.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function restoreReview() {
  const id = lookupId.value.trim()
  if (id) void loadResult(() => fetchReview(id))
}
</script>

<template>
  <div :class="embedded ? 'embedded-review' : 'shell'">
    <component :is="embedded ? 'section' : 'main'">
      <header v-if="!embedded">
        <h1>代码评审</h1>
        <span class="scope" v-if="!authenticated">本地演示</span>
      </header>
      <ReviewSubmissionPicker v-if="authenticated && mayReview" :key="currentActor?.user_id" :base-query="baseQuery" />
      <div v-if="hasSelection && !target" class="notice error" role="alert">
        {{ mayReview ? '作业链接不完整，请从批改页重新选择版本和文件。' : '当前账号无权评审作业。' }}
        <RouterLink :to="{ query: baseQuery }">返回粘贴评审</RouterLink>
      </div>
      <form v-if="authenticated && !hasSelection" class="review-lookup" @submit.prevent="restoreReview">
        <label for="review-id">查找历史评审</label>
        <div class="review-lookup-controls">
          <input id="review-id" v-model="lookupId" type="text" required placeholder="粘贴评审编号" />
          <button type="submit" :disabled="loading || !lookupId.trim()">查询</button>
        </div>
      </form>
      <section v-if="!hasSelection || target" class="workspace">
        <SubmissionDiff v-if="target" :key="target.submission_id + '/' + target.file_id" class="panel"
                        :target="target" :base-query="baseQuery">
          <button type="button" :disabled="loading" @click="review">{{ loading ? '分析中…' : '静态评审' }}</button>
        </SubmissionDiff>
        <div v-else class="panel editor">
          <div class="panel-head">
            <div><strong>代码编辑器</strong><small>{{ details.filename }}</small></div>
            <label class="review-language">
              代码语言
              <select v-model="language" :disabled="loading" @change="clearError">
                <option value="python">Python</option>
                <option value="c">C</option>
                <option value="java">Java</option>
              </select>
            </label>
          </div>
          <textarea ref="editor" v-model="source" :readonly="loading" wrap="off" spellcheck="false" aria-label="待评审代码" @input="clearError"></textarea>
          <div class="editor-foot">
            <span>{{ details.checks }}</span>
            <button type="button" :disabled="loading" @click="review">{{ loading ? '分析中…' : '开始评审' }}</button>
          </div>
        </div>
        <div class="panel result">
          <div class="panel-head">
            <div><strong>评审结果</strong><small>仅在本地静态分析，不执行代码</small></div>
            <span v-if="result && !isStale" class="scope">规则版本 {{ result.rule_version }}</span>
          </div>
          <div v-if="loading" class="notice" role="status">正在读取评审结果…</div>
          <div v-else-if="error" class="notice error" role="alert">{{ error }}</div>
          <div v-else-if="isStale" class="notice review-stale" role="status">
            <strong>代码或语言已修改。</strong> 请重新开始评审，查看当前版本的建议。
          </div>
          <div v-else-if="!result" class="empty"><svg width="44" height="44" fill="none" viewBox="0 0 40 40" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="6" y="5" width="28" height="30" rx="5"/><path d="M12 14h14m-14 6h9m-9 6h6m7 0 3 3 7-8"/></svg>{{ target ? '等待评审所选文件' : '开始评审后，可从这里定位到代码行' }}</div>
          <div v-else class="findings">
            <div class="summary" role="status">{{ result.summary }}</div>
            <div v-if="authenticated" class="review-record-id">
              <span>评审编号</span>
              <code>{{ result.review_id }}</code>
              <button type="button" class="review-copy" :disabled="copying" @click="copyReviewId">
                {{ copying ? '复制中…' : '复制编号' }}
              </button>
              <span role="status">{{ copyFeedback }}</span>
            </div>
            <p v-if="result.submission_id && result.file_id" class="review-location-note">
              作业提交 <code>{{ result.submission_id }}</code> · 文件 <code>{{ result.file_id }}</code><br>
              行号对应这次提交的原文件。
              <RouterLink
                v-if="!target && mayReview"
                :to="{ query: { ...baseQuery, submission_id: result.submission_id, file_id: result.file_id } }"
              >打开作业对比</RouterLink>
            </p>
            <p v-else-if="!reviewedCode" class="review-location-note">历史评审未保存源码，行号仅供参考。</p>
            <p v-else-if="count" class="review-location-note">点击行号可跳到编辑框中的对应代码。</p>
            <article v-for="finding in result.findings" :key="finding.id" class="finding">
              <div class="finding-top">
                <span :class="['severity', finding.severity]">
                  {{ finding.category === 'style' ? '代码风格' : '潜在正确性问题' }}
                </span>
                <span class="finding-location">
                  <span>{{ finding.file }}</span>
                  <button
                    v-if="canLocateLine(finding.line_start)"
                    type="button"
                    class="review-line-link"
                    :aria-label="lineLabel(finding.line_start, finding.line_end) + '，跳到起始行'"
                    @click="locateLine(finding.line_start)"
                  >
                    {{ lineLabel(finding.line_start, finding.line_end) }}
                  </button>
                  <span v-else>{{ lineLabel(finding.line_start, finding.line_end) }}</span>
                </span>
              </div>
              <b>{{ finding.title }}</b>
              <p>{{ finding.description }}</p>
              <small>{{ finding.suggestion }}</small>
            </article>
          </div>
        </div>
      </section>
    </component>
  </div>
</template>

<style scoped src="./review.css"></style>
