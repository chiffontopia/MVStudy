<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { fetchOutput } from "../experiments";
import { compareRuns, type Measurement, type RunComparisonResult, type RunTarget } from "./api";
import RunMeasurement from "./RunMeasurement.vue";

const props = defineProps<{ conversationId: string; result?: RunComparisonResult;
  targets?: RunTarget[]; size?: Measurement["size"] }>();
defineEmits<{ swap: []; close: [] }>();
const displayed = ref<{ result: RunComparisonResult; previews: string[] }>();
const failure = ref("");
const side = ref<"full" | "left" | "right">("full");
const reload = ref(0);
const format = new Intl.NumberFormat("zh-CN", { signDisplay: "exceptZero" });
const number = new Intl.NumberFormat("zh-CN");
const evidenceRegion = computed(() => {
  const labels = props.result?.items.map(({ region: { x, y, width, height }, size }) => {
    const right = x + width, bottom = y + height;
    if (!x && !y && right === size.width && bottom === size.height) return "全图";
    if (!y && bottom === size.height) {
      if (!x && right === Math.floor(size.width / 2)) return "左半区";
      if (x === Math.floor(size.width / 2) && right === size.width) return "右半区";
    }
    if (!x && right === size.width) {
      if (!y && bottom === Math.floor(size.height / 2)) return "上半区";
      if (y === Math.floor(size.height / 2) && bottom === size.height) return "下半区";
    }
    return `x [${x}, ${right}) · y [${y}, ${bottom})`;
  });
  return labels && (labels[0] === labels[1] ? labels[0] : "各自区域");
});
const reasons = {
  size_mismatch: "原图尺寸不同，只分别展示结果。",
  output_semantics: "输出语义或版本不同，不按白像素排名。",
  input_unverified: "缺少有效回执或可读原图，只分别展示结果。",
  input_mismatch: "未能核验两次使用同一原图，不计算位置差异。",
  polarity_mismatch: "前景极性不同，不计算新增或消失。",
};
const parameters: Record<string, string> = { threshold: "阈值", low: "低阈值", high: "高阈值",
  operation: "操作", kernel_size: "核大小", strength: "强度" };
const algorithms: Record<string, string> = { "binary-segment": "灰度阈值", morphology: "形态学", equalize: "均衡化",
  edge: "水平差分与双阈值", canny: "Canny 边缘检测" };
const role = computed(() => displayed.value?.result.items[0].source.algorithm_id === "canny" ? "白边缘" : "前景");
const metricLabels = computed<Record<string, string>>(() => ({
  added_pixels: "新增" + role.value, removed_pixels: "消失" + role.value, net_pixels: "净变化（B − A）", changed_pixels: "灰度变化位置",
}));
const deltas = computed(() => {
  const metrics = displayed.value?.result.comparison.metrics ?? {};
  return Object.entries(metricLabels.value).flatMap(([key, label]) => metrics[key]
    ? [{ key, label, value: metrics[key].value! }] : []);
});
const attribution = computed(() => {
  const constraint = displayed.value?.result.comparison.attribution;
  if (!constraint) return "";
  if (constraint.kind === "single_parameter") {
    return `唯一改动：${parameters[constraint.parameter] ?? constraint.parameter} ${constraint.from} → ${constraint.to}`;
  }
  return constraint.kind === "multiple_parameters" ? "多项参数改动，仅比较综合差异。"
    : constraint.kind === "same_parameters" ? "已核验参数相同。" : "";
});

watch(() => [props.conversationId, props.result, props.targets, side.value, reload.value] as const,
  async ([conversation, result, targets, selected], _, onCleanup) => {
    displayed.value = undefined;
    failure.value = "";
    const controller = new AbortController();
    const urls: string[] = [];
    onCleanup(() => {
      controller.abort();
      urls.forEach(url => URL.revokeObjectURL(url));
    });
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15_000)]);
    const size = props.size;
    const x = size ? Math.floor(size.width / 2) : 0;
    const region = size && selected !== "full" ? {
      x: selected === "left" ? 0 : x, y: 0, width: selected === "left" ? x : size.width - x, height: size.height,
    } : undefined;
    try {
      const measured = result ?? await compareRuns(conversation, targets!, region, signal);
      const photos = await Promise.all(measured.items.map(item => fetchOutput(item.run_id, item.source.file_id, signal)));
      if (signal.aborted) return;
      urls.push(...photos.map(photo => URL.createObjectURL(photo)));
      displayed.value = { result: measured, previews: urls };
    } catch (error) {
      if (!controller.signal.aborted) failure.value = error instanceof Error ? error.message : "无法读取两次运行的原图。";
    }
  }, { immediate: true });
</script>

<template>
  <section class="comparison" :aria-label="result ? '本轮实测对比' : '实验对比'">
    <header>
      <h3>{{ result ? '本轮实测对比 · ' + evidenceRegion : '实验对比' }}</h3>
      <div v-if="!result" class="comparison-controls">
        <select v-if="size && size.width >= 2" v-model="side" aria-label="对比区域">
          <option value="full">全图</option><option value="left">左半区</option><option value="right">右半区</option>
        </select>
        <button class="mv-btn" type="button" @click="$emit('swap')">交换 A / B</button>
        <button class="mv-btn" type="button" @click="$emit('close')">关闭对比</button>
      </div>
    </header>
    <div v-if="failure" class="comparison-controls">
      <p role="alert">{{ failure }} 可返回实验卡片单独查看。</p>
      <button type="button" class="mv-btn" @click="reload++">重试</button>
    </div>
    <p v-else-if="!displayed" role="status" class="basis">正在读取实验结果…</p>
    <template v-else>
      <dl v-if="deltas.length" class="deltas" aria-label="B 相对 A 的变化">
        <div v-for="{ key, label, value } in deltas" :key="key">
          <dt>{{ label }}</dt>
          <dd>{{ (key === 'net_pixels' ? format : number).format(value) }} <small>像素</small></dd>
        </div>
      </dl>
      <p v-if="displayed.result.comparison.reason" class="basis">{{ reasons[displayed.result.comparison.reason] }}</p>
      <p v-else-if="attribution" class="basis">{{ attribution }}</p>
      <div class="pair">
        <article v-for="(item, i) in displayed.result.items" :key="item.run_id" :aria-label="i ? 'B · 对照' : 'A · 基准'">
          <h4>{{ i ? 'B · 对照' : 'A · 基准' }}</h4>
          <a :href="'#result-' + item.run_id" :title="item.run_id">
            {{ algorithms[item.source.algorithm_id] ?? item.source.case_id }} · v{{ item.source.algorithm_version }}
          </a>
          <img :src="displayed.previews[i]" :alt="i ? 'B 的原始结果图' : 'A 的原始结果图'">
          <RunMeasurement :result="item" comparison />
        </article>
      </div>
    </template>
  </section>
</template>

<style scoped>
.comparison { display: grid; gap: 11px; padding: clamp(10px, 2vw, 16px); min-width: 0; border-radius: 10px; border: 1px solid var(--edge); background: #fafcff; }
header, .comparison-controls { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; justify-content: space-between; }
h3, h4, p, dl, dd { margin: 0; }
h3 { font-size: 16px; }
h4 { font-size: 14px; }
.mv-btn, select { min-height: 32px; padding: 4px 8px; font-size: 13px; }
.basis, dt, article a { color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
[role="alert"] { color: var(--danger); }
.pair, .deltas { display: grid; gap: 8px; }
.pair { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.pair article { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.pair img { display: block; width: 100%; aspect-ratio: 16 / 10; object-fit: contain; background: #18202c; border-radius: 5px; }
.deltas { grid-template-columns: repeat(auto-fit, minmax(min(120px, 100%), 1fr)); }
.deltas > div { padding: 7px 8px; border-radius: 6px; background: #edf4f9; }
dd { font-size: 18px; font-weight: 650; font-variant-numeric: tabular-nums; }
dd small { font-size: 12px; font-weight: 450; }
@media (max-width: 680px) {
  .deltas { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .deltas > div:only-child { grid-column: 1 / -1; }
}
</style>
