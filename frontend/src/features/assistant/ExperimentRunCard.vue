<script setup lang="ts">
import { ref, watch } from "vue";
import { fetchOutput, RunResultImage, runStatusText, useRunResult } from "../experiments";
import { measure, type Measurement, type RunTarget } from "./api";
import RunMeasurement from "./RunMeasurement.vue";

const props = defineProps<{ target: RunTarget; conversationId: string; canRerun: boolean; canAnalyze: boolean;
  comparisonSlot?: string; canPickComparison?: boolean }>();
defineEmits<{ rerun: []; analyze: []; pickComparison: [item: Measurement] }>();
const { run, error, previews, load } = useRunResult({ interval: 1000, errorText: "无法读取运行状态。" });
const measurement = ref<Measurement>();
const measurementError = ref("");
const measureAgain = ref(0);
const downloadError = ref("");
const reload = ref(0);
let view: AbortSignal;
const timeout = (signal: AbortSignal) => AbortSignal.any([signal, AbortSignal.timeout(10_000)]);

watch([() => props.target.run_id, reload], ([runId], _, onCleanup) => {
  const controller = new AbortController();
  view = controller.signal;
  downloadError.value = "";
  onCleanup(() => controller.abort());
  load(runId);
}, { immediate: true });

watch([() => props.conversationId, () => props.target.run_id, () => props.target.receipt, () => run.value?.status, measureAgain],
  async ([conversationId, runId, receipt, status], _, onCleanup) => {
    measurement.value = undefined;
    measurementError.value = "";
    if (status !== "succeeded" || run.value?.run_id !== runId) return;
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    try {
      const { items } = await measure(conversationId, { run_id: runId, ...(receipt ? { receipt } : {}) }, controller.signal);
      if (!controller.signal.aborted && items[0]?.run_id === runId) measurement.value = items[0];
    } catch (failure) {
      if (!controller.signal.aborted) measurementError.value = failure instanceof Error ? failure.message : "暂时无法统计结果。";
    }
  });

async function download(fileId: string) {
  const signal = view;
  const id = props.target.run_id;
  downloadError.value = "";
  try {
    const png = await fetchOutput(id, fileId, timeout(signal));
    if (signal.aborted) return;
    const url = URL.createObjectURL(png);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${id}-${fileId}.png`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (failure) {
    if (!signal.aborted) downloadError.value = failure instanceof Error ? failure.message : "无法下载实验产物。";
  }
}
</script>

<template>
  <section :id="'result-' + target.run_id" class="run-card" aria-label="实验运行">
    <header><h3>实验运行</h3><span class="status" role="status" :data-status="run?.status">{{ run ? runStatusText[run.status] : error ? '状态不可用' : '查询状态…' }}</span></header>
    <code>{{ target.run_id }}</code>
    <p v-if="run?.error" role="alert">{{ run.error.message }} <small>（{{ run.error.code }}）</small></p>
    <RunResultImage v-for="output in run?.outputs" :key="output.file_id"
                    :src="previews[output.file_id]" :alt="output.label + '运行结果'">
      <span>{{ output.label }}</span>
      <button type="button" class="mv-btn" @click="download(output.file_id)">下载 PNG</button>
    </RunResultImage>
    <RunMeasurement v-if="measurement" :result="measurement" />
    <div v-if="measurementError" class="actions">
      <p role="alert">{{ measurementError }}</p>
      <button type="button" class="mv-btn" @click="measureAgain++">重试统计</button>
    </div>
    <p v-if="downloadError" role="alert">{{ downloadError }}</p>
    <div v-if="error || canRerun || measurement" class="actions">
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="error" type="button" class="mv-btn" @click="reload++">重查状态</button>
      <button v-if="measurement" type="button" class="mv-btn" :disabled="!canAnalyze" @click="$emit('analyze')">分析结果</button>
      <button v-if="measurement" type="button" class="mv-btn" :aria-pressed="!!comparisonSlot"
              :disabled="!comparisonSlot && !canPickComparison" @click="$emit('pickComparison', measurement)">
        {{ comparisonSlot ? `移除 ${comparisonSlot}` : '加入对比' }}
      </button>
      <button v-if="canRerun" type="button" class="mv-btn" @click="$emit('rerun')">新建运行方案</button>
    </div>
  </section>
</template>

<style scoped>
.run-card { display: grid; gap: 8px; margin-top: 9px; padding: 12px; border: 1px solid var(--edge); border-radius: 9px; background: #fafcff; min-width: 0; }
header, figure :deep(figcaption), .actions { display: flex; gap: 8px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
h3 { font-size: 15px; }
.status { font-size: 13px; color: var(--muted); }
.status[data-status="succeeded"] { color: #16614f; }
.status[data-status="failed"], [role="alert"] { color: var(--danger); }
code { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
figure { margin: 0; }
figure :deep(img) { display: block; width: min(100%, 316px); max-height: 240px; object-fit: contain; border-radius: 6px; background: #18202c; }
figure :deep(figcaption) { margin-top: 4px; font-size: 13px; }
.mv-btn { min-height: 34px; padding: 5px 9px; }
</style>
