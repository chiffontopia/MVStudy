<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import {
  ApiError,
  fetchMembers,
  listAssignments,
  type AssignmentSummary,
  type Member,
  type TeacherHomeMetrics,
} from "./api";
import { currentActor } from "./session";

defineProps<{ data: TeacherHomeMetrics }>();

type Roster = { classId: string; members: Member[]; error: string };

const teacherClasses = computed(() =>
  (currentActor.value?.classes ?? []).filter((item) => item.relation === "teacher"),
);
const canReadCases = computed(
  () => currentActor.value?.permissions.includes("case.read") ?? false,
);

const rosters = ref<Roster[]>([]);
// 有任教班级时先显示“加载中”，避免请求返回前误报“暂无任教班级”。
const rosterLoading = ref(teacherClasses.value.length > 0);
const assignments = ref<AssignmentSummary[]>([]);
const assignmentsLoading = ref(true);
const assignmentsError = ref("");

function formatDue(dueAt: string | null | undefined): string {
  return dueAt ? dueAt.slice(0, 10) : "未设置";
}

async function loadRoster(classId: string): Promise<Roster> {
  try {
    const { items } = await fetchMembers(classId, "student");
    return { classId, members: items, error: "" };
  } catch (error) {
    return {
      classId,
      members: [],
      error: error instanceof ApiError ? error.message : "名册加载失败",
    };
  }
}

async function loadAssignments(): Promise<void> {
  try {
    assignments.value = (await listAssignments()).items;
    assignmentsError.value = "";
  } catch (error) {
    assignments.value = [];
    assignmentsError.value =
      error instanceof ApiError ? error.message : "任务清单加载失败，请稍后重试。";
  } finally {
    assignmentsLoading.value = false;
  }
}

onMounted(async () => {
  const classIds = teacherClasses.value.map((item) => item.class_id);
  const rosterTask = Promise.all(classIds.map((classId) => loadRoster(classId)));
  const assignmentTask = loadAssignments();
  rosters.value = await rosterTask;
  rosterLoading.value = false;
  await assignmentTask;
});
</script>

<template>
  <section class="card">
    <h2>教学概况</h2>
    <div class="metrics">
      <div class="metric">
        <span class="value">{{ data.case_count }}</span>
        <span class="label">可读案例</span>
        <span class="hint">你当前可读的案例数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.pending_grades }}</span>
        <span class="label">待批改</span>
        <span class="hint">已提交但尚未评分的次数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.active_students }}</span>
        <span class="label">活跃学生</span>
        <span class="hint">所教班级近 7 日有学习事件的学生</span>
      </div>
    </div>
    <p v-if="data.pending_grades === 0" class="empty">暂无待批改提交</p>
    <div v-if="canReadCases" class="links">
      <RouterLink to="/cases">课程案例</RouterLink>
    </div>
  </section>

  <section class="card">
    <h2>班级名册</h2>
    <p v-if="rosterLoading" class="empty">名册加载中…</p>
    <p v-else-if="rosters.length === 0" class="empty">暂无任教班级</p>
    <template v-else>
      <div v-for="roster in rosters" :key="roster.classId" class="roster">
        <h3>{{ roster.classId }}</h3>
        <p v-if="roster.error" class="error">{{ roster.error }}</p>
        <ul v-else-if="roster.members.length">
          <li v-for="member in roster.members" :key="member.user_id">
            {{ member.display_name }}（{{ member.user_id }}）
          </li>
        </ul>
        <p v-else class="empty">暂无学生</p>
      </div>
    </template>
  </section>

  <section class="card">
    <h2>我发布的任务</h2>
    <p v-if="assignmentsLoading" class="empty">任务清单加载中…</p>
    <ul v-else-if="assignments.length">
      <li v-for="item in assignments" :key="item.assignment_id">
        {{ item.title }} · {{ item.class_id }} · 截止 {{ formatDue(item.due_at) }}
      </li>
    </ul>
    <p v-else-if="assignmentsError" class="error">{{ assignmentsError }}</p>
    <p v-else class="empty">暂无已发布任务</p>
    <p class="hint">批改操作页面由教学任务模块的后续页面承接；本页只展示统计与清单。</p>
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
h3 {
  margin: 0 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #475467;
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
  margin: 6px 0 0;
  font-size: 13px;
  color: #98a2b3;
}
.error {
  margin: 6px 0 0;
  font-size: 13px;
  color: #b42318;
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
.roster {
  padding: 10px 0;
  border-top: 1px solid #f2f4f7;
}
ul {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.9;
  color: #344054;
}
</style>
