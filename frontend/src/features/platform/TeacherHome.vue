<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import HomeMetrics from "./HomeMetrics.vue";
import HomeTasks from "./HomeTasks.vue";
import {
  ApiError,
  fetchMembers,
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
const canGrade = computed(() => currentActor.value?.permissions.includes("grade.write"));
const canAnalyze = computed(() => currentActor.value?.permissions.includes("analytics.read"));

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

onMounted(async () => {
  rosters.value = await Promise.all(teacherClasses.value.map(item => loadRoster(item.class_id)));
  rosterLoading.value = false;
});
</script>

<template>
  <HomeMetrics :items="[
    {label: '可读案例', value: data.case_count, icon: 'courses', to: canReadCases ? '/cases' : undefined},
    {label: '待批改', value: data.pending_grades, icon: 'tasks', to: canGrade ? '/teacher/assignments' : undefined},
    {label: '近 7 天活跃学生', value: data.active_students, icon: 'people', to: canAnalyze ? '/assistant?tab=stats' : undefined},
  ]" />
  <div :class="{ columns: canGrade }">
    <HomeTasks v-if="canGrade" teacher />
    <section class="mv-card">
      <div class="section-head"><h2>班级名册</h2></div>
      <p v-if="rosterLoading" class="empty">名册加载中…</p>
      <p v-else-if="!rosters.length" class="empty">暂无任教班级</p>
      <div v-for="roster in rosters" :key="roster.classId" class="roster">
        <h3>{{ roster.classId }} 班 <span v-if="!roster.error">{{ roster.members.length }} 人</span></h3>
        <p v-if="roster.error" class="error">{{ roster.error }}</p>
        <ul v-else-if="roster.members.length">
          <li v-for="member in roster.members" :key="member.user_id">
            {{ member.display_name }}<span>{{ member.user_id }}</span>
          </li>
        </ul>
        <p v-else class="empty">暂无学生</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.columns { display:grid; gap:20px; grid-template-columns:1.6fr 1fr; align-items:start; }
.roster { padding-top:14px; border-top:1px solid var(--edge); }
.roster + .roster { margin-top:14px; }
h3, li { display:flex; justify-content:space-between; align-items:center; gap:8px; overflow-wrap:anywhere; }
ul { display:grid; gap:10px; padding:0; margin:14px 0 0; font-size:14px; }
span { font-size:13px; color:var(--muted); font-weight:400; }
@media(max-width:760px) { .columns { grid-template-columns:1fr; gap:14px; } }
</style>
