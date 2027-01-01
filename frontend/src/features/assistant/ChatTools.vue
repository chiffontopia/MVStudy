<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";
import { currentActor } from "../platform";

defineProps<{ chat?: string }>();

const trigger = ref<HTMLButtonElement>();
const panel = ref<HTMLDialogElement>();
const canAnalyze = computed(() => currentActor.value?.permissions.includes("analytics.read")
  && ["teacher", "admin"].includes(currentActor.value.role_id));
const tools = [
  { tab: "ask", label: "课程问答" },
  { tab: "run", label: "算法运行" },
  { tab: "review", label: "代码评审" },
  { tab: "stats", label: "班级学情" },
];
</script>

<template>
  <button ref="trigger" class="mv-btn" type="button" aria-haspopup="dialog"
          @click="panel?.showModal()">工具</button>
  <dialog ref="panel" class="tools-panel" aria-labelledby="chat-tools-title" @close="trigger?.focus()">
    <header>
      <h2 id="chat-tools-title">助教工具</h2>
      <button class="mv-btn" type="button" autofocus @click="panel?.close()">关闭</button>
    </header>
    <nav aria-label="助教工具">
      <RouterLink v-for="{ tab, label } in tools.filter(tool => tool.tab !== 'stats' || canAnalyze)" :key="tab"
                  class="mv-btn" :to="{ path: '/assistant', query: { tab, chat } }">{{ label }}</RouterLink>
    </nav>
  </dialog>
</template>

<style scoped>
.tools-panel { inset: 16px 16px 16px auto; margin: 0; max-height: calc(100dvh - 32px); width: min(320px, calc(100% - 32px));
  color: var(--ink); background: white; border: 1px solid var(--edge); border-radius: 14px; padding: 18px; }
.tools-panel::backdrop { background: rgb(24 36 57 / 32%); }
header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 18px; }
h2 { font-size: 18px; }
nav { display: grid; gap: 8px; }
nav .mv-btn { min-height: 44px; justify-content: flex-start; }
@media (max-width: 680px) {
  .tools-panel { inset: auto 12px 12px; width: auto; max-width: none; }
}
</style>
