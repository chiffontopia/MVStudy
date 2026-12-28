<script setup lang="ts">
import { RouterView } from "vue-router";
import PlatformNav from "./features/platform/PlatformNav.vue";
import { currentActor } from "./features/platform/session";

function validate(event: Event) {
  const el = event.target;
  if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement)) return;
  el.setCustomValidity("");
  if (event.type !== "invalid") return;
  const v = el.validity;
  let message = "请检查填写的内容。";
  if (v.valueMissing) message = el instanceof HTMLSelectElement ? "请选择一项。" : "请填写此字段。";
  else if (el instanceof HTMLInputElement) {
    if (v.rangeUnderflow) message = "不能小于 " + el.min + "。";
    else if (v.rangeOverflow) message = "不能大于 " + el.max + "。";
    else if (v.stepMismatch) message = "请输入符合步长的数值。";
    else if (v.badInput) message = el.type === "number" ? "请输入数字。" : "请输入完整的日期和时间。";
  }
  el.setCustomValidity(message);
}
</script>

<template>
  <div class="mv-app" @invalid.capture="validate" @input.capture="validate" @change.capture="validate">
    <PlatformNav v-if="currentActor && !$route.meta.public" />
    <RouterView />
  </div>
</template>

<style>
:root {
  --ink: #192b47;
  --muted: #586983;
  --edge: #dce3ef;
  --accent: #2458c6;
  --soft: #eef4ff;
  --danger: #ac312b;
  color: var(--ink);
  background: #f4f7fb;
  font: 15px/1.55 "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  font-synthesis: none;
}
body { margin: 0; }
*, *::before, *::after { box-sizing: border-box; }
:where(h1,h2,h3,p) { margin: 0; }
:where(h1) { font-size: 26px; line-height: 1.35; letter-spacing: .02em; }
:where(h2) { font-size: 18px; }
:where(h3) { font-size: 15px; }
:where(a) { color: var(--accent); text-underline-offset: 3px; }
:where(button, input, select, textarea) { font: inherit; color: inherit; }
:where(button, select, summary) { cursor: pointer; }
:where(button:disabled, input:disabled, select:disabled) { cursor: not-allowed; opacity: .62; }
:where(input:not([type=checkbox],[type=radio],[type=file],[type=range],[type=hidden]), select, textarea) {
  border: 1px solid #c7d2e1; border-radius: 8px; padding: 9px 12px; min-width: 0;
  max-width: 100%; background: white; font-size: 14px; line-height: 1.45;
}
:where(input[type=checkbox], input[type=radio]) { accent-color: var(--accent); }
:where(input::placeholder,textarea::placeholder) { color: #78879f; }
:focus-visible { outline: 3px solid #6096ee; outline-offset: 2px; }
.mv-page { width: 100%; max-width: 1120px; margin: auto; padding: 32px 24px 54px; }
.mv-card { padding: 22px; background: #fff; border: 1px solid var(--edge); border-radius: 12px; min-width: 0; }
.mv-btn {
  display: inline-flex; justify-content: center; align-items: center; gap: 7px; text-decoration: none;
  padding: 9px 16px; line-height: 1.45; min-height: 40px; font-size: 14px; font-weight: 600;
  border-radius: 8px; border: 1px solid #ccd7e7; color: var(--ink); background: #fff;
}
.mv-btn:not(:disabled):hover { color: var(--accent); border-color: #9bb6ec; background: var(--soft); }
.mv-btn.primary { color: white; background: var(--accent); border-color: var(--accent); }
.mv-btn.primary:not(:disabled):hover { color: #fff; background: #1747ac; }
@media (max-width: 680px) {
  .mv-page { padding: 22px 16px 38px; }
  .mv-card { padding: 16px; }
  :where(h1) { font-size: 23px; }
}
</style>
