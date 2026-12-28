<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { listCases, readCase, type CaseListItem, type CaseMaterial } from "../cases";
import { currentActor } from "../platform";
import { publishTask, updateTask, type Assignment, type AssignmentSettings } from "./api";

const props = defineProps<{ task?: Assignment }>();
const emit = defineEmits<{
  published: [id: string, recipientCount: number];
  updated: [assignment: Assignment];
}>();

function localDeadline(value: string) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

const currentDeadline = props.task ? localDeadline(props.task.due_at) : "";
const title = ref(props.task?.title ?? "");
const instructions = ref(props.task?.instructions ?? "");
const deadline = ref(currentDeadline);
const allowLate = ref(props.task?.allow_late ?? false);
const resubmit = ref(props.task?.allow_resubmit_after_grade ?? true);
const classes = computed(() => currentActor.value?.classes.filter((item) => item.relation === "teacher") ?? []);
const classId = ref(classes.value.length === 1 ? classes.value[0].class_id : "");
const kind = ref<"experiment" | "homework">("homework");
const courses = ref<CaseListItem[]>([]);
const caseId = ref("");
const latestVersion = computed(() => courses.value.find((item) => item.case_id === caseId.value)?.version ?? 0);
const version = ref<number | "">("");
const reference = ref("");
const references = ref<CaseMaterial[]>([]);
const checkedVersion = ref(false);
const casesError = ref("");
const versionError = ref("");
const error = ref("");
const busy = ref(false);
const loadingCases = ref(false);
const loadingVersion = ref(false);
const controller = new AbortController();
onBeforeUnmount(() => controller.abort());

async function loadCases() {
  loadingCases.value = true;
  casesError.value = "";
  try {
    const result = await listCases();
    if (!controller.signal.aborted) courses.value = result.items;
  } catch (reason) {
    if (!controller.signal.aborted) casesError.value = message(reason, "无法读取课程案例。");
  } finally {
    if (!controller.signal.aborted) loadingCases.value = false;
  }
}

if (!props.task && classes.value.length) void loadCases();

watch([caseId, version], async ([id, selectedVersion], _, onCleanup) => {
  let current = true;
  onCleanup(() => { current = false; });
  checkedVersion.value = false;
  reference.value = "";
  references.value = [];
  versionError.value = "";
  loadingVersion.value = false;
  if (!id || selectedVersion === "" || !Number.isInteger(selectedVersion)) return;
  loadingVersion.value = true;
  try {
    const detail = await readCase(id, selectedVersion);
    if (!current || controller.signal.aborted) return;
    references.value = detail.materials.filter((item) => item.kind === "reference");
    checkedVersion.value = true;
  } catch (reason) {
    if (current && !controller.signal.aborted) versionError.value = message(reason, "无法读取所选版本。");
  } finally {
    if (current && !controller.signal.aborted) loadingVersion.value = false;
  }
});

function message(reason: unknown, fallback: string) {
  return reason instanceof Error ? reason.message : fallback;
}

async function save() {
  if (busy.value) return;
  error.value = "";
  const cleanTitle = title.value.trim();
  const cleanInstructions = instructions.value.trim();
  if (!cleanTitle || !cleanInstructions) {
    error.value = "请填写任务标题和要求。";
    return;
  }
  const changedDeadline = !props.task || currentDeadline !== deadline.value;
  const date = new Date(deadline.value);
  if (changedDeadline && (!Number.isFinite(date.getTime()) || date.getTime() <= Date.now())) {
    error.value = "请选择晚于现在的截止时间。";
    return;
  }
  const { signal } = controller;
  busy.value = true;
  try {
    const settings: Omit<AssignmentSettings, "due_at"> = {
      title: cleanTitle, instructions: cleanInstructions,
      allow_late: allowLate.value,
      allow_resubmit_after_grade: resubmit.value,
    };
    if (props.task) {
      const patch = changedDeadline ? { ...settings, due_at: date.toISOString() } : settings;
      const task = await updateTask(props.task.assignment_id, patch, signal);
      if (!signal.aborted) emit("updated", task);
    } else {
      if (!classId.value || !caseId.value || version.value === "" || !checkedVersion.value) {
        error.value = "请选择任教班级和有效的课程版本。";
        return;
      }
      const result = await publishTask({
        ...settings, due_at: date.toISOString(), class_id: classId.value, case_id: caseId.value, version: version.value,
        kind: kind.value, reference_file_id: reference.value || undefined,
      }, signal);
      if (!signal.aborted) emit("published", result.assignment_id, result.recipient_count);
    }
  } catch (reason) {
    if (!signal.aborted) error.value = message(reason, "无法保存任务，请重试。");
  } finally {
    if (!signal.aborted) busy.value = false;
  }
}
</script>

<template>
  <p v-if="!task && !classes.length" class="muted">暂无任教班级，不能发布任务。</p>
  <form v-else @submit.prevent="save">
    <fieldset :disabled="busy">
      <div v-if="!task" class="assignment-fields">
        <label>班级
          <select v-model="classId" required>
            <option disabled value="">选择任教班级</option>
            <option v-for="item in classes" :key="item.class_id" :value="item.class_id">{{ item.class_id }}</option>
          </select>
        </label>
        <label>任务类型
          <select v-model="kind">
            <option value="homework">作业</option>
            <option value="experiment">实验</option>
          </select>
        </label>
        <label>课程案例
          <select v-model="caseId" required :disabled="loadingCases || !courses.length" @change="version = latestVersion || ''">
            <option disabled value="">{{ loadingCases ? "正在读取案例…" : courses.length ? "选择案例" : "暂无可选案例" }}</option>
            <option v-for="item in courses" :key="item.case_id" :value="item.case_id">{{ item.title }}</option>
          </select>
        </label>
        <label>案例版本
          <input v-model.number="version" type="number" min="1" :max="latestVersion" step="1" required :disabled="!caseId" />
        </label>
        <div v-if="casesError" class="form-error" role="alert">
          {{ casesError }} <button type="button" class="mv-btn" @click="loadCases">重试</button>
        </div>
        <div v-if="loadingVersion" class="muted span-fields" role="status">正在核对案例版本…</div>
        <p v-if="versionError" class="form-error" role="alert">{{ versionError }}</p>
        <label v-if="references.length" class="span-fields">参考文件（选填）
          <select v-model="reference">
            <option value="">不绑定</option>
            <option v-for="item in references" :key="item.material_id" :value="item.file_id">{{ item.title }}</option>
          </select>
        </label>
      </div>
      <label>任务标题<input v-model.trim="title" required /></label>
      <label>任务要求<textarea v-model.trim="instructions" rows="4" required /></label>
      <label>截止时间（本地时间）<input v-model="deadline" type="datetime-local" required /></label>
      <div class="rules" aria-label="提交规则">
        <label><input v-model="allowLate" type="checkbox" /> 允许截止后补交</label>
        <label><input v-model="resubmit" type="checkbox" /> 允许批改后重交</label>
      </div>
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <button type="submit" class="mv-btn primary" :disabled="!task && !checkedVersion">
        {{ busy ? "正在保存…" : task ? "保存修改" : "发布任务" }}
      </button>
    </fieldset>
  </form>
</template>

<style scoped>
fieldset { display: grid; gap: 16px; padding: 0; margin: 0; border: 0; min-width: 0; }
label { display: grid; gap: 6px; font-size: .9rem; font-weight: 600; min-width: 0; }
input:not([type=checkbox]), select, textarea { display: block; width: 100%; }
.assignment-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.span-fields, .form-error { grid-column: 1 / -1; }
.form-error { margin: 0; color: #a52c25; }
.muted { color: #4c5d75; }
.rules { display: flex; flex-wrap: wrap; gap: 10px 22px; }
.rules label { display: flex; align-items: center; min-height: 36px; }
button[type=submit] { justify-self: start; }
@media (max-width: 520px) { .assignment-fields { grid-template-columns: 1fr; } }
</style>
