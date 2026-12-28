<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { ApiError, currentActor, fetchMembers } from "../platform";
import { downloadAttachment, readableTime, type Submission } from "../submissions/api";
import AssignmentForm from "./AssignmentForm.vue";
import { listTasks, readGradebook, readSubmission, readTask, saveGrade, type Assignment, type GradeRow } from "./api";

const route = useRoute();
const router = useRouter();
const base = "/teacher/assignments";
const pathFor = (id: string) => base + "/" + encodeURIComponent(id);
const assignmentId = computed(() => typeof route.params.assignmentId === "string" ? route.params.assignmentId : "");
const creating = computed(() => !assignmentId.value && route.query.new === "1");
const allowed = computed(() => currentActor.value?.role_id === "teacher" && currentActor.value.permissions.includes("grade.write"));

const tasks = ref<Assignment[]>([]);
const task = ref<Assignment>();
const rows = ref<GradeRow[]>([]);
const names = ref(new Map<string, string>());
const selected = ref<GradeRow>();
const submission = ref<Submission>();
const score = ref<number | "">("");
const comment = ref("");
const editing = ref(false);
const listBusy = ref(false);
const detailBusy = ref(false);
const rosterBusy = ref(false);
const submissionBusy = ref(false);
const savingGrade = ref(false);
const message = ref("");
const listError = ref("");
const detailError = ref("");
const rosterError = ref("");
const attachmentError = ref("");
const gradeError = ref("");
const submissionHeading = ref<HTMLElement>();
const gradeNotice = ref<HTMLElement>();
const labels = { missing: "未交", pending: "待批", graded: "已批" };
const statuses = ["pending", "graded", "missing"] as const;
const counts = computed(() => Object.fromEntries(statuses.map((status) =>
  [status, rows.value.filter((row) => row.status === status).length])));

let listController: AbortController | undefined;
let detailController: AbortController | undefined;
let selectController: AbortController | undefined;
onBeforeUnmount(() => {
  listController?.abort();
  detailController?.abort();
  selectController?.abort();
});

function errorText(reason: unknown, fallback: string) {
  return reason instanceof Error ? reason.message : fallback;
}

async function refreshList() {
  listController?.abort();
  const { signal } = listController = new AbortController();
  listError.value = "";
  listBusy.value = true;
  try {
    const { items } = await listTasks(signal);
    if (!signal.aborted) tasks.value = items;
  } catch (reason) {
    if (!signal.aborted) listError.value = errorText(reason, "无法读取已发布任务。");
  } finally {
    if (!signal.aborted) listBusy.value = false;
  }
}

async function refreshRoster(id: string, signal: AbortSignal) {
  rosterError.value = "";
  rosterBusy.value = true;
  try {
    const gradebook = await readGradebook(id, signal);
    if (!signal.aborted) rows.value = gradebook.items;
  } catch (reason) {
    if (!signal.aborted) {
      rows.value = [];
      rosterError.value = errorText(reason, "无法读取应交名单。");
    }
  } finally {
    if (!signal.aborted) rosterBusy.value = false;
  }
}

function clearSelection() {
  selectController?.abort();
  selected.value = submission.value = undefined;
  score.value = comment.value = "";
  attachmentError.value = gradeError.value = "";
  savingGrade.value = submissionBusy.value = false;
}

async function loadDetail(id: string) {
  detailController?.abort();
  const { signal } = detailController = new AbortController();
  clearSelection();
  detailError.value = rosterError.value = message.value = "";
  task.value = undefined;
  rows.value = [];
  names.value = new Map();
  editing.value = detailBusy.value = rosterBusy.value = false;
  if (!allowed.value || !id) return;
  detailBusy.value = true;
  try {
    const data = await readTask(id, signal);
    if (signal.aborted) return;
    task.value = data;
    void refreshRoster(id, signal);
    // U5 gives current display names; a former member still belongs to the fixed recipient snapshot.
    void fetchMembers(data.class_id, "student").then(({ items }) => {
      if (!signal.aborted) names.value = new Map(items.map((member) => [member.user_id, member.display_name]));
    }).catch(() => {});
  } catch (reason) {
    if (!signal.aborted) detailError.value = errorText(reason, "无法读取任务。");
  } finally {
    if (!signal.aborted) detailBusy.value = false;
  }
}

watch(allowed, (permitted) => {
  if (permitted) void refreshList();
  else {
    listController?.abort();
    tasks.value = [];
  }
}, { immediate: true });
watch([assignmentId, allowed, creating], ([id]) => { void loadDetail(id); }, { immediate: true });

async function published(id: string, count: number) {
  await router.push(pathFor(id));
  if (assignmentId.value === id) message.value = `任务已发布，${count} 人应交。`;
  void refreshList();
}

function updated(data: Assignment) {
  task.value = data;
  editing.value = false;
  message.value = "任务设置已保存。";
  void refreshList();
}

async function selectRow(row: GradeRow) {
  if (!row.submission_id || savingGrade.value) return;
  clearSelection();
  message.value = "";
  const { signal } = selectController = new AbortController();
  selected.value = row;
  score.value = row.score ?? "";
  comment.value = row.comment ?? "";
  submissionBusy.value = true;
  await nextTick();
  if (signal.aborted) return;
  submissionHeading.value?.focus();
  try {
    const detail = await readSubmission(row.submission_id, signal);
    if (!signal.aborted) submission.value = detail;
  } catch (reason) {
    if (!signal.aborted) attachmentError.value = errorText(reason, "无法读取该次提交。");
  } finally {
    if (!signal.aborted) submissionBusy.value = false;
  }
}

async function download(file: Submission["files"][number]) {
  const id = submission.value?.submission_id;
  const signal = selectController?.signal;
  if (!id || !signal) return;
  attachmentError.value = "";
  try {
    await downloadAttachment(id, file.file_id, file.name, signal);
  } catch (reason) {
    if (!signal.aborted) attachmentError.value = errorText(reason, "附件下载失败。");
  }
}

async function grade() {
  const id = submission.value?.submission_id;
  const signal = selectController?.signal;
  if (!id || !signal || savingGrade.value) return;
  gradeError.value = message.value = "";
  if (score.value === "" || !Number.isFinite(score.value) || score.value < 0 || score.value > 100) {
    gradeError.value = "请输入 0 至 100 之间的分数。";
    return;
  }
  const context = detailController?.signal;
  savingGrade.value = true;
  try {
    const saved = await saveGrade(id, score.value, comment.value, signal);
    if (signal.aborted) return;
    const row = rows.value.find((item) => item.submission_id === id);
    if (row) Object.assign(row, saved);
    message.value = `第 ${submission.value?.revision} 版的成绩已保存。`;
  } catch (reason) {
    if (signal.aborted) return;
    if (reason instanceof ApiError && reason.status === 409 && context) {
      clearSelection();
      gradeError.value = "学生已提交新版本，原评分未保存。请重新选择并查看最新提交。";
      await nextTick();
      gradeNotice.value?.focus();
      if (context.aborted) return;
      await refreshRoster(assignmentId.value, context);
    } else {
      gradeError.value = errorText(reason, "成绩保存失败。");
    }
  } finally {
    if (!signal.aborted) savingGrade.value = false;
  }
}
</script>

<template>
  <main class="mv-page teaching-page">
    <header class="heading">
      <h1>教学任务</h1>
      <RouterLink v-if="allowed && !creating" class="mv-btn primary" :to="{ path: base, query: { new: '1' } }">发布新任务</RouterLink>
      <RouterLink v-if="allowed && creating" class="mv-btn" :to="base">返回任务</RouterLink>
    </header>
    <p v-if="!allowed" role="alert">当前账号没有教师任务权限。</p>
    <div v-else class="teaching-grid">
      <section class="mv-card task-picker" aria-label="已发布的任务">
        <h2>已发布任务</h2>
        <p v-if="listBusy" class="muted" role="status">正在读取任务…</p>
        <p v-else-if="listError" role="alert">
          {{ listError }} <button type="button" class="mv-btn" @click="refreshList">重试</button>
        </p>
        <p v-else-if="!tasks.length" class="muted">暂无已发布任务。</p>
        <ul v-else class="task-list">
          <li v-for="item in tasks" :key="item.assignment_id">
            <RouterLink :to="pathFor(item.assignment_id)" :class="{ active: item.assignment_id === assignmentId }">
              <strong>{{ item.title }}</strong>
              <span>{{ item.class_id }} · {{ item.kind === "experiment" ? "实验" : "作业" }}</span>
              <span>截止 {{ readableTime(item.due_at) }}</span>
            </RouterLink>
          </li>
        </ul>
      </section>

      <div class="teaching-content">
        <section v-if="creating" class="mv-card">
          <h2>发布任务</h2>
          <AssignmentForm @published="published" />
        </section>
        <section v-else-if="detailBusy" class="mv-card muted" role="status">正在读取任务详情…</section>
        <section v-else-if="detailError" class="mv-card" role="alert">
          {{ detailError }} <button type="button" class="mv-btn" @click="loadDetail(assignmentId)">重试</button>
        </section>
        <section v-else-if="!task" class="mv-card muted">
          {{ tasks.length ? "选择一项任务查看应交名单和成绩。" : "发布第一项任务后，可在这里查看提交并批改。" }}
        </section>
        <template v-else>
          <section class="mv-card">
            <div class="heading">
              <h2>{{ task.title }}</h2>
              <button v-if="task.can_edit" type="button" class="mv-btn" @click="editing = !editing">
                {{ editing ? "取消修改" : "修改任务" }}
              </button>
            </div>
            <p class="muted task-meta">
              {{ task.class_id }} · {{ task.kind === "experiment" ? "实验" : "作业" }} ·
              <RouterLink :to="`/cases/${encodeURIComponent(task.case_id)}/versions/${task.version}`">案例第 {{ task.version }} 版</RouterLink>
              · 截止 {{ readableTime(task.due_at) }}
            </p>
            <AssignmentForm v-if="editing" :task="task" @updated="updated" />
            <template v-else>
              <p class="task-instructions">{{ task.instructions }}</p>
              <p class="muted">
                {{ task.allow_late ? "允许截止后补交" : "截止后关闭提交" }} ·
                {{ task.allow_resubmit_after_grade ? "允许批改后重交" : "批改后不可重交" }}
              </p>
            </template>
          </section>

          <section class="mv-card">
            <h2>应交名单</h2>
            <p v-if="rosterBusy" class="muted" role="status">正在读取名单…</p>
            <p v-else-if="rosterError" role="alert">
              {{ rosterError }}
              <button v-if="detailController" type="button" class="mv-btn" @click="refreshRoster(assignmentId, detailController.signal)">重试</button>
            </p>
            <p v-else-if="!rows.length" class="muted">发布时没有应交学生。</p>
            <template v-else>
              <ul class="roster-counts" aria-label="名单统计">
                <li v-for="status in statuses" :key="status"><span :class="status">{{ labels[status] }} <strong>{{ counts[status] }}</strong></span></li>
              </ul>
              <div class="roster-scroll">
                <table>
                  <thead><tr><th scope="col">学生</th><th scope="col">提交</th><th scope="col">成绩</th><th scope="col"><span class="sr-only">操作</span></th></tr></thead>
                  <tbody>
                    <tr v-for="row in rows" :key="row.student_id" :class="{ chosen: selected?.student_id === row.student_id }">
                      <th scope="row">{{ names.get(row.student_id) || row.student_id }}
                        <small v-if="names.has(row.student_id)">{{ row.student_id }}</small>
                      </th>
                      <td>{{ labels[row.status] }}<span v-if="row.revision"> · 第 {{ row.revision }} 版</span></td>
                      <td>{{ row.score === null ? "—" : `${row.score} 分` }}</td>
                      <td>
                        <button v-if="row.submission_id" type="button" class="mv-btn" :disabled="savingGrade"
                                :aria-label="`查看 ${names.get(row.student_id) || row.student_id} 的提交`"
                                @click="selectRow(row)">查看提交</button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
          </section>

          <p v-if="message" class="mv-card feedback success" role="status">{{ message }}</p>
          <p v-if="gradeError" ref="gradeNotice" class="mv-card feedback danger" role="alert" tabindex="-1">{{ gradeError }}</p>
          <section v-if="selected" class="mv-card">
            <h2 ref="submissionHeading" tabindex="-1">{{ names.get(selected.student_id) || selected.student_id }} · 第 {{ selected.revision }} 版</h2>
            <p v-if="submissionBusy" class="muted" role="status">正在读取提交…</p>
            <p v-if="attachmentError" role="alert">
              {{ attachmentError }}
              <button v-if="!submission" class="mv-btn" type="button" @click="selectRow(selected)">重试</button>
            </p>
            <template v-if="submission">
              <p class="muted">提交于 {{ readableTime(submission.submitted_at) }}</p>
              <p v-if="submission.note" class="task-instructions">{{ submission.note }}</p>
              <ul class="attachments">
                <li v-for="file in submission.files" :key="file.file_id">
                  <span>{{ file.name }} <small v-if="file.parent_file_id">包内源码</small></span>
                  <button type="button" class="mv-btn" :aria-label="`下载 ${file.name}`" @click="download(file)">下载</button>
                  <RouterLink v-if="file.kind === 'code' && file.encoding === 'utf-8' && file.byte_size > 0"
                              class="mv-btn" :aria-label="`评审 ${file.name}`"
                              :to="{ path: '/reviews', query: { submission_id: submission.submission_id, file_id: file.file_id } }">评审源码</RouterLink>
                </li>
              </ul>
              <form class="grade-form" @submit.prevent="grade">
                <label>分数（0–100）<input v-model.number="score" type="number" required min="0" max="100" step=".01" :disabled="savingGrade" /></label>
                <label>评语<textarea v-model="comment" rows="3" :disabled="savingGrade" /></label>
                <button type="submit" class="mv-btn primary" :disabled="savingGrade">
                  {{ savingGrade ? "正在保存…" : "保存成绩" }}
                </button>
              </form>
            </template>
          </section>
        </template>
      </div>
    </div>
  </main>
</template>

<style scoped>
.teaching-page { --line: #dce3ef; }
.heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
.teaching-page > .heading { margin-bottom: 20px; }
h1, h2 { margin: 0; }
h2 { font-size: 1.18rem; }
.teaching-content h2 { margin-bottom: 8px; }
.teaching-grid { display: grid; grid-template-columns: minmax(220px, 270px) minmax(0, 1fr); align-items: start; gap: 18px; }
.teaching-content { display: grid; gap: 16px; min-width: 0; }
.task-list, .roster-counts, .attachments { list-style: none; padding: 0; }
.task-list { display: grid; gap: 4px; margin: 14px -8px 0; }
.task-list a { color: inherit; text-decoration: none; display: grid; padding: 10px 9px; border-radius: 8px; gap: 2px; }
.task-list a:hover, .task-list a:focus-visible, .task-list a.active { background: #edf3ff; }
.task-list a.active strong { color: #1d4dab; }
.task-list a span, .muted, small { color: #4c5d75; }
.task-list a span, small { font-size: .83rem; }
.task-list a strong, .task-instructions, .attachments span, h2 { overflow-wrap: anywhere; }
.task-instructions { white-space: pre-wrap; margin: 12px 0; }
.roster-counts { display: flex; flex-wrap: wrap; gap: 8px; }
.roster-counts span { display: inline-block; padding: 3px 9px; border-radius: 6px; background: #eff2f7; font-size: .88rem; }
.roster-counts .pending { background: #fff5e2; color: #784707; }
.roster-counts .graded { background: #edf8f2; color: #256241; }
.roster-scroll { overflow: auto; }
table { width: 100%; border-collapse: collapse; text-align: left; font-size: .92rem; }
th, td { padding: 10px 8px; border-bottom: 1px solid var(--line); }
thead { color: #4c5d75; }
tbody th small { display: block; font-weight: normal; }
tr.chosen { background: #edf3ff; }
.attachments { margin: 14px 0; border-top: 1px solid var(--line); }
.attachments li { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 9px 0; border-bottom: 1px solid var(--line); }
.attachments span { flex: 1 1 150px; min-width: 0; }
.grade-form { display: grid; gap: 12px; }
.grade-form label { display: grid; gap: 6px; font-size: .9rem; font-weight: 600; }
.grade-form input { max-width: 140px; }
.grade-form button { justify-self: start; }
.feedback { margin: 0; }
.success { color: #256241; background: #edf8f2; }
.danger { color: #a52c25; background: #fff2ef; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
@media (max-width: 720px) { .teaching-grid { grid-template-columns: 1fr; } }
@media (max-width: 460px) { th, td { padding: 9px 5px; } }
</style>
