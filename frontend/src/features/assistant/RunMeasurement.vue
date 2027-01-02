<script setup lang="ts">
import { computed } from "vue";
import type { Measurement } from "./api";

const props = defineProps<{ result: Measurement; followup?: boolean; comparison?: boolean }>();
const number = new Intl.NumberFormat("zh-CN");
const percent = new Intl.NumberFormat("zh-CN", { style: "percent", maximumSignificantDigits: 4 });
const units = { px: " 像素", gray: "", levels: " 级", ratio: "" };
const names: Record<string, string> = {
  edge_pixels: "白边缘", edge_density: "白边缘密度", edge_share: "占全图白边缘",
  foreground_pixels: "输出前景", foreground_ratio: "前景占比",
  input_foreground_pixels: "输入前景", added_pixels: "新增前景", removed_pixels: "消失前景",
  gray_min: "最低灰度", gray_max: "最高灰度", gray_levels: "有效灰度级", changed_pixels: "灰度改变",
};
const isFull = computed(() => {
  const { region: { x, y, width, height }, size } = props.result;
  return x === 0 && y === 0 && width === size.width && height === size.height;
});
const metrics = computed(() => Object.entries(names).flatMap(([key, name]) => {
  const item = props.result.metrics[key];
  if (!item || key === "edge_share" && isFull.value) return [];
  return [{ key, name, shown: item.value === null ? "无定义" : item.unit === "ratio"
    ? percent.format(item.value) : number.format(item.value) + units[item.unit], denominator: item.denominator }];
}));
const regionShown = computed(() => {
  const { region: { x, y, width, height } } = props.result;
  return isFull.value
    ? `全图 · ${width} × ${height} 像素`
    : `x [${x}, ${x + width}) · y [${y}, ${y + height}) · ${width} × ${height} 像素`;
});
const charts = computed(() => Object.entries(props.result.histograms).map(([source, bins]) => {
  const max = Math.max(1, ...bins);
  const levels = bins.flatMap((count, i) => count ? [{ i, count }] : []);
  const path = levels.map(({ i, count }) => `M${i + 0.5} 70V${70 - 68 * count / max}`).join("");
  return { source, title: source === "input" ? "输入灰度直方图" : "输出灰度直方图", max, levels, path };
}));
</script>

<template>
  <section class="result-measurement" :aria-label="followup ? '本轮实测' : '基础统计'">
    <header>
      <h4 v-if="!comparison">{{ followup ? '本轮实测' : metrics.length || charts.length ? '基础统计' : '产物尺寸' }}</h4>
      <span>{{ regionShown }}</span>
      <a v-if="followup" :href="'#result-' + result.run_id">查看产物</a>
    </header>
    <dl v-if="metrics.length">
      <div v-for="{ key, name, shown, denominator } in metrics" :key="key">
        <dt>{{ name }}</dt><dd>{{ shown }}</dd>
        <small v-if="denominator !== undefined">分母：{{ number.format(denominator) }}{{ key === 'edge_share' ? ' 个全图白边缘' : ' 个区域像素' }}</small>
      </div>
    </dl>
    <p v-if="result.source.algorithm_id === 'morphology' && result.metrics.input_foreground_pixels" class="basis">口径：输入非零、输出白色为前景。</p>
    <p v-if="result.input_basis === 'input_unavailable' || (result.input_basis === 'receipt_missing' && result.source.algorithm_id !== 'canny')"
       class="basis">{{ result.input_basis === 'input_unavailable' ? '原图不可读' : '无有效运行回执' }} · 仅统计结果图</p>
    <figure v-for="{ source, title, max, levels, path } in charts" :key="source" class="histogram">
      <figcaption>{{ title }}</figcaption>
      <div class="histogram-grid">
        <div class="y-axis"><span>{{ number.format(max) }}</span><span>0</span></div>
        <svg viewBox="-4 0 264 70" preserveAspectRatio="none" role="img" :aria-label="title + '，横轴灰度 0 到 255，纵轴像素数 0 到 ' + max">
          <path d="M0 35H256M64 0V70M128 0V70M192 0V70" class="grid-lines" />
          <path :d="path" class="histogram-bars" />
        </svg>
        <div class="x-axis" aria-hidden="true"><span>0</span><span>64</span><span>128</span><span>192</span><span>255</span></div>
      </div>
      <details><summary>灰度频数 · {{ levels.length }} 个非零档</summary>
        <ul><li v-for="{ i, count } in levels" :key="i">灰度 {{ i }}：{{ number.format(count) }} 像素</li></ul>
      </details>
    </figure>
  </section>
</template>

<style scoped>
.result-measurement { display: grid; gap: 8px; border-top: 1px solid var(--edge); padding: 9px 0 2px; min-width: 0; }
header { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: 10px; row-gap: 3px; }
h4, p, dl, figure { margin: 0; }
h4, figcaption { font-size: 14px; font-weight: 650; }
header span, header a, .basis, dt, small, details { font-size: 12px; }
header span, .basis, dt, small, details { color: var(--muted); }
dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 135px), 1fr)); gap: 6px; }
dl div { background: #edf4f9; padding: 6px 8px; border-radius: 5px; }
dd { margin: 2px 0; font-size: 16px; font-weight: 650; font-variant-numeric: tabular-nums; }
.histogram { width: min(100%, 420px); display: grid; gap: 5px; }
.histogram-grid { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 3px 5px; color: var(--muted); font: 11px/1.2 system-ui; }
.histogram-grid svg { display: block; width: 100%; height: 78px; border-bottom: 1px solid #8298a7; border-left: 1px solid #8298a7; background: #f2f7fa; }
.grid-lines { stroke: #dae6ed; fill: none; stroke-width: 1; }
.histogram-bars { stroke: #126277; fill: none; stroke-width: 1; }
.x-axis { grid-column: 2; display: flex; justify-content: space-between; padding-inline: 4px; }
.y-axis { display: flex; flex-direction: column; justify-content: space-between; text-align: right; }
details ul { max-height: 126px; overflow: auto; margin: 4px 0 0; padding-left: 20px; }
</style>
