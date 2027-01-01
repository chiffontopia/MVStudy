<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { paramDisplay, paramLabel, type Draft } from "./experimentDraft";
import type { RunSelection } from "./api";

defineProps<{ draft: Draft; selection: RunSelection; busy: boolean }>();
defineEmits<{ close: []; confirm: [] }>();
const dialog = ref<HTMLDialogElement>();
onMounted(() => { dialog.value?.showModal?.(); });
onBeforeUnmount(() => { dialog.value?.close?.(); });
</script>

<template>
  <dialog ref="dialog" class="run-confirmation" aria-labelledby="run-confirm-title"
          @cancel.prevent="!busy && $emit('close')">
    <h2 id="run-confirm-title">核对实验方案</h2>
    <p>{{ draft.title }} · 案例 v{{ selection.version }}<span v-if="draft.title === draft.algorithm?.name"> · 算法 v{{ selection.algorithm_version }}</span></p>
    <p v-if="draft.title !== draft.algorithm?.name">{{ draft.algorithm?.name }} · 算法 v{{ selection.algorithm_version }}</p>
    <div class="source">
      <img v-if="draft.preview" :src="draft.preview" alt="实验输入">
      <p>{{ draft.image?.name }}</p>
    </div>
    <dl><div v-for="(value, name) in selection.params" :key="name">
      <dt>{{ paramLabel(draft, name) }}</dt><dd>{{ paramDisplay(value) }}</dd>
    </div></dl>
    <footer>
      <button class="mv-btn" type="button" autofocus :disabled="busy" @click="$emit('close')">返回编辑</button>
      <button class="mv-btn primary" type="button" :disabled="busy" @click="$emit('confirm')">{{ busy ? '正在确认…' : '确认运行' }}</button>
    </footer>
  </dialog>
</template>

<style scoped>
.run-confirmation { position: fixed; inset: 0; width: min(420px, calc(100% - 32px)); max-height: calc(100dvh - 32px); margin: auto; overflow: auto; border: 1px solid var(--edge); border-radius: 16px; padding: 20px; color: var(--ink); }
.run-confirmation::backdrop { background: #17263e68; }
h2 { margin: 0 0 10px; font-size: 19px; }
p { margin: 5px 0; color: var(--muted); overflow-wrap: anywhere; }
.source { display: flex; align-items: center; gap: 9px; margin-top: 10px; }
.source img { width: 84px; height: 56px; object-fit: contain; border-radius: 6px; background: var(--soft); }
dl { display: grid; gap: 7px; margin: 14px 0; padding: 12px 0; border-block: 1px solid var(--edge); font-size: 14px; }
dl div { display: flex; justify-content: space-between; gap: 12px; overflow-wrap: anywhere; }
dd { min-width: 0; margin: 0; font-weight: 600; font-variant-numeric: tabular-nums; }
footer { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
</style>
