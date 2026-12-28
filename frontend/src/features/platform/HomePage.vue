<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink, useRouter } from "vue-router";
import {
  ApiError,
  fetchHome,
  type AdminHomeMetrics,
  type HomeMetrics,
  type StudentHomeMetrics,
  type TeacherHomeMetrics,
} from "./api";
import { permissionNote } from "./permission-notes";
import AdminHome from "./AdminHome.vue";
import StudentHome from "./StudentHome.vue";
import TeacherHome from "./TeacherHome.vue";
import { currentActor, signOut } from "./session";

const router = useRouter();
const actor = computed(() => currentActor.value);
const canGrade = computed(() => actor.value?.role_id === "teacher" && actor.value.permissions.includes("grade.write"));
const canAnalyze = computed(() => actor.value?.permissions.includes("analytics.read") && ["teacher","admin"].includes(actor.value.role_id));
const home = ref<HomeMetrics | null>(null);
const loading = ref(true);
const homeError = ref("");

const studentData = computed<StudentHomeMetrics | null>(() =>
  home.value?.role_id === "student" ? home.value : null,
);
const teacherData = computed<TeacherHomeMetrics | null>(() =>
  home.value?.role_id === "teacher" ? home.value : null,
);
const adminData = computed<AdminHomeMetrics | null>(() =>
  home.value?.role_id === "admin" ? home.value : null,
);

function handleSignOut(): void {
  signOut();
  void router.replace({ path: "/login" });
}

async function loadHome(): Promise<void> {
  loading.value = true;
  homeError.value = "";
  try {
    home.value = await fetchHome();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      handleSignOut();
      return;
    }
    homeError.value =
      error instanceof ApiError ? error.message : "首页数据加载失败，请稍后重试。";
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadHome();
});
</script>

<template>
  <main v-if="actor" class="mv-page dashboard">
    <header class="home-heading">
      <h1>{{ actor.role_id === 'teacher' ? '教学概览' : actor.role_id === 'admin' ? '平台概览' : '学习概览' }}</h1>
      <div class="home-actions">
        <RouterLink v-if="canAnalyze" class="mv-btn" to="/assistant?tab=stats">班级学情与周报</RouterLink>
        <RouterLink v-if="canGrade" class="mv-btn primary" to="/teacher/assignments?new=1">
          <svg width="17" height="17" viewBox="0 0 20 20" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 10h14M10 3v14"/></svg>
          发布任务
        </RouterLink>
        <RouterLink v-if="actor.permissions.includes('submission.write')" class="mv-btn" to="/submissions/inspect-files">作业附件预检</RouterLink>
        <RouterLink v-if="actor.permissions.includes('admin.roles')" class="mv-btn" to="/admin/roles">角色权限</RouterLink>
        <RouterLink v-if="actor.permissions.includes('admin.users')" class="mv-btn primary" to="/admin/users">用户管理</RouterLink>
      </div>
    </header>
    <section v-if="loading" class="mv-card" role="status">正在加载首页数据…</section>
    <section v-else-if="homeError" class="mv-card error-card" role="alert">
      <p>{{ homeError }}</p>
      <button type="button" class="mv-btn" @click="loadHome">重试</button>
    </section>
    <StudentHome v-else-if="studentData" :data="studentData" />
    <TeacherHome v-else-if="teacherData" :data="teacherData" />
    <AdminHome v-if="actor.role_id === 'admin'" :data="adminData" />
    <details class="mv-card profile">
      <summary>我的账号与权限</summary>
      <dl>
        <dt>用户编号</dt><dd>{{ actor.user_id }}</dd>
        <dt>所属班级</dt><dd>{{ actor.classes.map(c => c.class_id + (c.relation === 'teacher' ? '（任教）' : '（在读）')).join('、') || '暂无班级' }}</dd>
        <dt>功能权限</dt><dd>{{ actor.permissions.map(code => permissionNote(code).label).join('、') || '暂无授权' }}</dd>
      </dl>
    </details>
  </main>
</template>

<style>
.dashboard { display:grid; gap:20px; }
.home-heading, .home-actions, .dashboard .section-head, .dashboard .error-card {
  display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;
}
.home-actions { justify-content:flex-start; gap:10px; }
.dashboard .metrics { display:grid; grid-auto-flow:column; grid-auto-columns:minmax(0,1fr); gap:16px; }
.dashboard .metric { display:grid; grid-template-columns:1fr auto; align-items:center; padding:18px 22px; color:inherit; text-decoration:none; }
.dashboard .metric:is(a):hover { border-color:#99b8f7; box-shadow:0 4px 18px #19459409; }
.dashboard .metric .label { color:var(--muted); font-size:14px; }
.dashboard .metric .value { font-size:30px; font-weight:650; grid-row:2; font-variant-numeric:tabular-nums; }
.dashboard .metric svg { grid-column:2; grid-row:1/3; width:42px; padding:10px; background:var(--soft); color:var(--accent); border-radius:12px; }
.dashboard .metric:nth-child(2) svg { color:#ab571b; background:#fff2e2; }
.dashboard .metric:nth-child(3) svg { color:#117966; background:#e1f5f0; }
.dashboard .section-head { margin-bottom:16px; font-size:14px; }
.dashboard .section-head a { text-decoration:none; }
.dashboard .muted, .dashboard .empty { font-size:14px; color:var(--muted); }
.dashboard .error, .dashboard .error-card { color:var(--danger); }
.dashboard .profile { padding:15px 22px; font-size:14px; color:var(--muted); }
.profile dl { display:grid; grid-template-columns:80px minmax(0,1fr); gap:10px; margin:16px 0 4px; }
.profile dd { margin:0; color:var(--ink); overflow-wrap:anywhere; }
@media(max-width:760px) {
  .dashboard { gap:14px; }
  .dashboard .metrics { gap:8px; }
  .dashboard .metric { padding:14px 8px; text-align:center; grid-template-columns:1fr; }
  .dashboard .metric .value { font-size:24px; }
  .dashboard .metric .label { font-size:13px; }
  .dashboard .metric svg { display:none; }
  .dashboard .admin-metrics { grid-template-columns:1fr 1fr; grid-auto-flow:row; }
}
</style>
