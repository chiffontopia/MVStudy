<script setup lang="ts">
import { onMounted, ref } from "vue";
import { listAssignments, type AssignmentSummary } from "./api";
const props = defineProps<{ teacher?: boolean }>();
const base = props.teacher ? "/teacher/assignments" : "/student/assignments";
const items = ref<AssignmentSummary[]>([]);
const status = ref("任务加载中…");
onMounted(async () => {
  try {
    items.value = (await listAssignments()).items.slice(0, 5);
    status.value = items.value.length ? "" : "暂无任务";
  } catch (error) {
    status.value = error instanceof Error ? error.message : "任务读取失败。";
  }
});
</script>
<template>
  <section class="mv-card">
    <div class="section-head">
      <h2>{{ teacher ? "我发布的任务" : "我的任务与成绩" }}</h2>
      <RouterLink :to="base">{{ teacher ? "管理全部作业" : "查看全部" }} →</RouterLink>
    </div>
    <p v-if="status" class="muted">{{ status }}</p>
    <RouterLink v-for="item in items" :key="item.assignment_id" class="task" :to="base + '/' + encodeURIComponent(item.assignment_id)">
      <span class="kind">{{ item.kind === 'experiment' ? '实验' : '作业' }}</span>
      <div><strong>{{ item.title }}</strong><span>{{ item.class_id }} · 截止 {{ new Date(item.due_at).toLocaleString('zh-CN', {dateStyle:'short',timeStyle:'short'}) }}</span></div>
      <svg width="18" height="18" viewBox="0 0 18 18" stroke="currentColor" fill="none" stroke-width="1.7" aria-hidden="true"><path d="m6 4 5 5-5 5"/></svg>
    </RouterLink>
  </section>
</template>
<style scoped>
.task { display:flex; align-items:center; gap:14px; padding:15px 0; border-top:1px solid #e9eef6; text-decoration:none; color:var(--ink); }
.task:last-child { padding-bottom:0; }
.kind { background:var(--soft); color:var(--accent); flex:none; font-size:13px; padding:4px 9px; border-radius:6px; }
.task div { flex:1; min-width:0; overflow-wrap:anywhere; }
.task div span { display:block; margin-top:4px; font-size:13px; color:var(--muted); }
.task:hover { color:var(--accent); }
</style>
