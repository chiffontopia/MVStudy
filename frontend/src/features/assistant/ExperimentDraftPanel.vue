<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import type { ParamRule, ParamValue } from "../experiments";
import { algorithmKey, invalidParameter, paramLabel, rulesOf, type Draft } from "./experimentDraft";

const props = defineProps<{ draft: Draft; canRun: boolean; ready: boolean; actionError?: string }>();
const emit = defineEmits<{ close: []; choose: [key: string]; change: [params: Record<string, ParamValue>]; image: [source: File | string]; retry: []; review: [] }>();
const root = ref<HTMLElement>();
const issue = computed(() => invalidParameter(props.draft));
const choiceLabels: Record<string, string> = { x: "水平方向", y: "垂直方向", both: "两个方向", erode: "腐蚀", dilate: "膨胀",
  open: "开运算", close: "闭运算", load: "上料", inspect: "检测", sort: "分拣", detect: "识别", locate: "定位", harvest: "采摘" };

watch(() => [props.draft.messageId, props.draft.loading] as const, async ([, loading]) => {
  if (loading) return;
  await nextTick();
  if (!root.value || root.value.contains(document.activeElement) && !document.activeElement?.matches('[data-field="close"]')) return;
  const field = props.draft.error ? "retry" : !props.draft.algorithm && props.draft.catalog.items.length ? "algorithm"
    : issue.value?.field ?? (props.draft.algorithm && !props.draft.image && props.canRun ? "image" : "close");
  const control = [...root.value.querySelectorAll<HTMLElement>("[data-field]")].find(element => element.dataset.field === field);
  control?.focus();
}, { immediate: true });

function change(name: string, rule: ParamRule, event: Event) {
  const control = event.target as HTMLInputElement;
  const value = rule.type === "boolean" ? control.checked : rule.type === "string" || control.value === ""
    ? control.value : control.valueAsNumber;
  emit("change", { [name]: value });
}

function upload(event: Event) {
  const control = event.target as HTMLInputElement;
  if (control.files?.[0]) emit("image", control.files[0]);
  control.value = "";
}
</script>

<template>
  <aside id="experiment-panel" ref="root" class="experiment-panel" aria-labelledby="experiment-title" @keydown.esc.stop="$emit('close')">
    <header>
      <div><h2 id="experiment-title">编辑实验</h2><p>{{ draft.title }} · v{{ draft.selection.version }}</p></div>
      <button type="button" class="mv-btn" data-field="close" @click="$emit('close')">返回对话</button>
    </header>
    <p v-if="draft.loading" role="status">正在读取案例与算法…</p>
    <div v-else-if="draft.error" class="state">
      <p role="alert">{{ draft.error }}</p><button type="button" class="mv-btn" data-field="retry" @click="$emit('retry')">重试</button>
    </div>
    <div v-else class="sections">
      <label v-if="draft.catalog.items.length" class="field">
        <span>算法</span>
        <select data-field="algorithm" :value="draft.algorithm ? algorithmKey(draft.algorithm) : ''"
                @change="$emit('choose', ($event.target as HTMLSelectElement).value)">
          <option value="" disabled>选择算法</option>
          <option v-for="item in draft.catalog.items" :key="algorithmKey(item)" :value="algorithmKey(item)">{{ item.name }}</option>
        </select>
      </label>
      <p v-else>{{ draft.catalog.unavailable?.length ? '该案例的算法尚未部署。' : '该版本没有绑定算法。' }}</p>
      <div v-if="draft.algorithm" class="state">
        <h3>参数</h3>
        <label v-for="(rule, name) in rulesOf(draft)" :key="name" class="field" :class="{ check: rule.type === 'boolean' }">
          <span>{{ paramLabel(draft, name) }}</span>
          <select v-if="rule.enum" :aria-label="paramLabel(draft, name)" :data-field="name" :value="draft.params[name]"
                  @change="change(name, rule, $event)">
            <option v-for="value in rule.enum" :key="value" :value="value">{{ choiceLabels[value] ?? value }}</option>
          </select>
          <input v-else-if="rule.type === 'boolean'" type="checkbox" :aria-label="paramLabel(draft, name)"
                 :data-field="name" :checked="draft.params[name] === true" @change="change(name, rule, $event)">
          <input v-else :type="rule.type === 'string' ? 'text' : 'number'" :aria-label="paramLabel(draft, name)"
                 :data-field="name" :value="draft.params[name]" :min="rule.minimum" :max="rule.maximum"
                 :step="rule.type === 'integer' ? 1 : 'any'" :minlength="rule.minLength" :maxlength="rule.maxLength"
                 :aria-invalid="issue?.field === name ? true : undefined" :aria-describedby="issue?.field === name ? 'draft-input-issue' : undefined"
                 @input="change(name, rule, $event)">
        </label>
        <p v-if="issue" id="draft-input-issue" class="error" role="alert">{{ issue.text }}</p>
      </div>
      <div v-if="draft.algorithm" class="state image-field">
        <h3>输入图片</h3>
        <div v-if="draft.preview" class="preview">
          <img :src="draft.preview" alt="当前实验输入预览"><span>{{ draft.image?.name }}</span>
        </div>
        <template v-if="canRun">
          <label class="mv-btn upload">
            {{ draft.image ? "替换图片" : "选择图片" }}
            <input data-field="image" type="file" accept="image/png,image/jpeg" :aria-label="draft.image ? '替换图片' : '选择图片'" @change="upload">
          </label>
          <button v-for="sample in draft.samples" :key="sample.material_id" type="button" class="mv-btn"
                  @click="$emit('image', sample.material_id)">使用{{ draft.samples.length === 1 ? '课程样图' : sample.title }}</button>
          <p v-if="draft.imageLoading" role="status">正在读取图片…</p>
          <p v-if="draft.imageError" class="error" role="alert">{{ draft.imageError }}</p>
        </template>
        <p v-else>当前账号没有实验运行权限。</p>
      </div>
      <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
      <button v-if="ready" class="mv-btn primary" type="button" aria-haspopup="dialog" @click="$emit('review')">核对并运行</button>
    </div>
  </aside>
</template>

<style scoped>
.experiment-panel { overflow: auto; padding: 16px; border: 1px solid var(--edge); border-radius: 14px; background: white; min-width: 0; }
header { display: flex; gap: 9px; justify-content: space-between; align-items: flex-start; padding-bottom: 14px; margin-bottom: 14px; border-bottom: 1px solid var(--edge); }
h2 { font-size: 18px; }
h3 { font-size: 14px; }
header p { color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
header button { white-space: nowrap; min-height: 34px; padding: 5px 9px; }
.state, .sections, .field, .preview { display: grid; gap: 8px; }
.sections { gap: 14px; }
.image-field { border-top: 1px solid var(--edge); padding-top: 13px; }
.field { font-size: 14px; min-width: 0; gap: 4px; }
.field input:not([type="checkbox"]), .field select { width: 100%; min-width: 0; }
.check { display: flex; align-items: center; justify-content: space-between; }
.check input { min-height: auto; width: 18px; height: 18px; }
.preview img { width: 100%; height: 104px; object-fit: contain; border-radius: 8px; background: #f0f3f9; }
.preview span { font-size: 13px; color: var(--muted); overflow-wrap: anywhere; }
.upload { position: relative; overflow: hidden; cursor: pointer; color: var(--accent); border-color: #d8e5ff; background: var(--soft); }
.upload input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
.upload:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
.error { color: var(--danger); font-size: 13px; }
</style>
