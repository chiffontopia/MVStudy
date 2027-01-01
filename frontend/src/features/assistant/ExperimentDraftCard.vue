<script setup lang="ts">
import { computed } from "vue";
import { invalidParameter, paramDisplay, paramLabel, type Draft } from "./experimentDraft";

const props = defineProps<{ draft: Draft; expanded: boolean; canRun: boolean; ready: boolean; actionError?: string }>();
defineEmits<{ edit: []; apply: []; review: [] }>();
const issue = computed(() => {
  const draft = props.draft;
  if (draft.loading) return "正在读取算法…";
  if (draft.error) return "案例或算法暂不可用";
  if (!draft.algorithm) return draft.catalog.items.length ? "请选择算法" : "没有已部署算法";
  if (!props.canRun) return "当前账号没有实验运行权限";
  if (draft.imageLoading) return "正在读取图片…";
  return invalidParameter(draft)?.text ?? (!draft.image ? "请选择输入图片" : "");
});
</script>

<template>
  <section class="experiment-card" aria-label="实验方案">
    <header><span>实验草稿</span><span>修订 {{ draft.revision }}</span></header>
    <h3>{{ draft.title }}</h3>
    <p v-if="draft.algorithm && draft.algorithm.name !== draft.title" class="algorithm">{{ draft.algorithm.name }}</p>
    <div class="summary">
      <img v-if="draft.preview" :src="draft.preview" alt="当前实验输入">
      <dl v-if="draft.algorithm">
        <div v-for="(value, name) in draft.params" :key="name"><dt>{{ paramLabel(draft, name) }}</dt><dd>{{ paramDisplay(value) }}</dd></div>
      </dl>
    </div>
    <p v-if="issue" class="issue" aria-live="polite">{{ issue }}</p>
    <p v-if="actionError" class="issue" role="alert">{{ actionError }}</p>
    <div class="actions">
      <button class="mv-btn" type="button" :id="'edit-draft-' + draft.messageId" aria-controls="experiment-panel"
              :aria-expanded="expanded" @click="$emit('edit')">{{ expanded ? '收起方案' : '编辑方案' }}</button>
      <button v-if="ready && !expanded" class="mv-btn primary" type="button" aria-haspopup="dialog" @click="$emit('review')">核对并运行</button>
      <template v-if="draft.suggestion">
        <span class="suggestion">建议：{{ Object.entries(draft.suggestion.params).map(([name, value]) => `${paramLabel(draft, name)} ${paramDisplay(value)}`).join('、') }}</span>
        <button class="mv-btn" type="button" @click="$emit('apply')">采用建议</button>
      </template>
    </div>
  </section>
</template>

<style scoped>
.experiment-card { display: grid; gap: 7px; margin-top: 10px; border: 1px solid var(--edge); border-inline-start: 3px solid var(--accent); border-radius: 9px; padding: 12px; background: #f8faff; }
header { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px 14px; color: var(--muted); font-size: 12px; }
h3 { font-size: 15px; overflow-wrap: anywhere; }
.summary, .actions, dl, dl div { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.summary:empty { display: none; }
dl { margin: 0; font-size: 13px; }
dl div { gap: 4px; }
dt, .issue { color: var(--muted); }
dd { margin: 0; font-weight: 600; font-variant-numeric: tabular-nums; }
.summary img { width: 46px; height: 33px; object-fit: contain; border-radius: 4px; background: #e9eef5; }
.issue, .suggestion, .algorithm { font-size: 13px; }
.actions .mv-btn { min-height: 32px; padding: 5px 10px; }
</style>
