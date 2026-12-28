<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { ApiError, publishVersion, uploadMaterial, type CaseDetail, type PublishResult } from "./api";

const props = defineProps<{ detail: CaseDetail }>();
const emit = defineEmits<{
  cancel: [];
  refresh: [];
  published: [result: PublishResult];
}>();

const { title, category, level, description } = props.detail;
const draft = ref({ title, category, level, description });
const rows = ref(props.detail.materials.map((material) => ({
  ...material, file: null as File | null, uploadedId: "",
})));
const pending = ref(false);
const stale = ref(false);
const error = ref("");
const titleInput = ref<HTMLInputElement | null>(null);
const controller = new AbortController();
onMounted(() => titleInput.value?.focus());
onUnmounted(() => controller.abort());

function selectFile(row: typeof rows.value[number], event: Event) {
  const input = event.currentTarget as HTMLInputElement;
  if (input.files?.[0]) {
    row.file = input.files[0];
    row.uploadedId = "";
  }
  input.value = "";
}

async function save() {
  if (pending.value || stale.value) return;
  error.value = "";
  if (rows.value.some((row) => !row.title)) {
    error.value = "请填写每份材料的标题。";
    return;
  }
  pending.value = true;
  try {
    for (const row of rows.value) {
      if (row.file && !row.uploadedId) {
        row.uploadedId = (await uploadMaterial(row.file, controller.signal)).file_id;
      }
    }
    if (controller.signal.aborted) return;
    const result = await publishVersion(props.detail.case_id, {
      ...draft.value,
      base_version: props.detail.version,
      algorithms: props.detail.algorithms,
      materials: rows.value.map((row) => ({
        title: row.title, kind: row.kind, visibility: row.visibility, file_id: row.uploadedId || row.file_id,
      })),
    });
    if (!controller.signal.aborted) emit("published", result);
  } catch (cause) {
    stale.value = cause instanceof ApiError && cause.code === "stale_case_version";
    error.value = cause instanceof ApiError ? cause.message : "无法发布新版，请稍后重试。";
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <form class="mv-card editor" @submit.prevent="save">
    <h1>编辑案例</h1>
    <p>修改将发布为新版本，已有任务仍使用原版。</p>
    <fieldset :disabled="pending">
      <div class="editor-fields">
        <label class="wide">标题<input ref="titleInput" v-model.trim="draft.title" required /></label>
        <label>分类<input v-model.trim="draft.category" required /></label>
        <label>难度<input v-model.trim="draft.level" required /></label>
        <label class="wide">说明<textarea v-model.trim="draft.description" rows="4" required /></label>
      </div>
      <details v-if="rows.length">
        <summary>修订材料（{{ rows.length }} 份）</summary>
        <div v-for="row in rows" :key="row.material_id" class="material-edit">
          <label>材料标题<input v-model.trim="row.title" /></label>
          <div class="file-controls">
            <span>{{ row.visibility === 'staff' ? '仅教职工可见' : '课程可见' }}</span>
            <label class="mv-btn file-select">
              选择替换文件
              <input type="file" :aria-label="`替换${row.title}的文件`" @change="selectFile(row, $event)" />
            </label>
            <template v-if="row.file">
              <span class="file-name">{{ row.file.name }}</span>
              <button type="button" class="mv-btn" @click="row.file = null; row.uploadedId = ''">保留原文件</button>
            </template>
          </div>
        </div>
      </details>
      <p v-if="error" class="editor-error" role="alert">{{ error }}</p>
      <div class="editor-actions">
        <button v-if="stale" type="button" class="mv-btn primary" @click="emit('refresh')">放弃草稿并刷新</button>
        <button v-else type="submit" class="mv-btn primary">
          {{ pending ? '正在发布…' : '发布新版本' }}
        </button>
        <button type="button" class="mv-btn" @click="emit('cancel')">取消</button>
      </div>
    </fieldset>
  </form>
</template>

<style scoped>
.editor { margin-block-end: 16px; }
p { margin: 8px 0 16px; color: #475467; }
fieldset { padding: 0; margin: 0; border: 0; min-width: 0; }
.editor-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.wide { grid-column: 1 / -1; }
label:not(.file-select) { display: grid; gap: 5px; color: #344054; font-size: 14px; }
input:not([type=file]), textarea { width: 100%; }
details { margin-block: 16px; border-block: 1px solid var(--edge); }
summary { padding: 12px 0; color: var(--accent); font-weight: 600; cursor: pointer; }
.material-edit { padding: 10px 0; border-top: 1px solid var(--edge); }
.editor-actions, .file-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.editor-actions { margin-top: 16px; }
.file-controls { margin-top: 7px; font-size: 13px; }
.file-select { position: relative; }
.file-select input { position: absolute; width: 1px; height: 1px; opacity: 0; }
.file-select:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
.file-name { overflow-wrap: anywhere; }
.editor-error { color: var(--danger); }
@media (max-width: 580px) { .editor-fields { grid-template-columns: 1fr; } }
</style>
