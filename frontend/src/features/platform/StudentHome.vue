<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";
import type { StudentHomeMetrics } from "./api";
import { currentActor } from "./session";

defineProps<{ data: StudentHomeMetrics }>();

// 与首页“学习工具”一致：只展示当前角色有权限进入的入口，避免点进去被路由守卫弹回首页。
const canReadCases = computed(
  () => currentActor.value?.permissions.includes("case.read") ?? false,
);
const canSubmit = computed(
  () => currentActor.value?.permissions.includes("submission.write") ?? false,
);
</script>

<template>
  <section class="card">
    <h2>我的学习概况</h2>
    <div class="metrics">
      <div class="metric">
        <span class="value">{{ data.case_count }}</span>
        <span class="label">可学案例</span>
        <span class="hint">你当前可读的案例数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.assignment_count }}</span>
        <span class="label">应交任务</span>
        <span class="hint">老师布置给你的任务数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.to_submit }}</span>
        <span class="label">待交任务</span>
        <span class="hint">还没有提交任何版本的任务</span>
      </div>
    </div>

    <p v-if="data.assignment_count === 0" class="empty">暂无任务</p>
    <p v-else-if="data.to_submit === 0" class="empty">全部任务都已提交</p>

    <div v-if="canReadCases || canSubmit" class="links">
      <RouterLink v-if="canReadCases" to="/cases">课程案例</RouterLink>
      <RouterLink v-if="canSubmit" to="/student/assignments">我的任务与成绩</RouterLink>
    </div>
  </section>
</template>

<style scoped>
.card {
  background: #fff;
  border: 1px solid #e2e6ec;
  border-radius: 10px;
  padding: 18px 20px;
  margin-bottom: 14px;
}
h2 {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 600;
  color: #344054;
}
.metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.metric {
  flex: 1 1 120px;
  padding: 12px 14px;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
}
.value {
  display: block;
  font-size: 24px;
  font-weight: 600;
  color: #101828;
}
.label {
  display: block;
  margin-top: 2px;
  font-size: 13px;
  color: #344054;
}
.hint {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: #98a2b3;
}
.empty {
  margin: 10px 0 0;
  font-size: 13px;
  color: #98a2b3;
}
.links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 14px;
}
.links a {
  padding: 8px 14px;
  border: 1px solid #d0d5dd;
  border-radius: 6px;
  color: #1d4ed8;
  font-size: 13px;
  text-decoration: none;
}
.links a:hover {
  background: #eff4ff;
}
</style>
