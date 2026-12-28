<script setup lang="ts">
import { useRouter } from "vue-router";
import { currentActor as actor, roleLabel, signOut } from "./session";
import PlatformMark from "./PlatformMark.vue";

const router = useRouter();
function logout() {
  signOut();
  void router.replace("/login");
}
</script>
<template>
  <header v-if="actor" class="top">
    <div class="bar">
      <RouterLink class="logo" to="/" aria-label="机器视觉学习平台首页">
        <PlatformMark />机器视觉
      </RouterLink>
      <nav aria-label="主导航">
        <RouterLink to="/">首页</RouterLink>
        <RouterLink v-if="actor.permissions.includes('case.read')" to="/cases"
          :class="{ active: $route.path.startsWith('/cases/') }">课程案例</RouterLink>
        <RouterLink v-if="actor.role_id === 'teacher' && actor.permissions.includes('grade.write')"
          to="/teacher/assignments" :class="{ active: $route.name === 'teacher-assignments' }">作业管理</RouterLink>
        <RouterLink v-if="actor.permissions.includes('submission.write')" to="/student/assignments"
          :class="{ active: $route.path.startsWith('/student/') }">我的任务</RouterLink>
        <RouterLink to="/assistant">智能助教</RouterLink>
        <RouterLink to="/reviews">代码评审</RouterLink>
      </nav>
      <div class="account">
        <span class="initial" aria-hidden="true">{{ actor.display_name?.slice(0, 1) }}</span>
        <span>{{ actor.display_name }}<small>{{ roleLabel(actor.role_id) }}</small></span>
        <button type="button" @click="logout">退出登录</button>
      </div>
    </div>
  </header>
</template>

<style scoped>
.top { background: white; border-bottom: 1px solid var(--edge); }
.bar, .logo, nav, .account { display:flex; align-items:center; }
.bar { max-width:1120px; margin:auto; padding:0 24px; gap:clamp(20px,4vw,56px); }
.logo, nav a { color:var(--ink); white-space:nowrap; text-decoration:none; }
.logo { font-size:19px; font-weight:700; gap:10px; letter-spacing:.03em; }
.logo svg { width:35px; }
nav { gap:clamp(16px,2.5vw,32px); }
nav a { display:grid; place-items:center; height:68px; position:relative; color:#4f617b; font-weight:500; }
nav a:is(.router-link-exact-active,.active), nav a:hover, button:hover { color:var(--accent); }
nav a:is(.router-link-exact-active,.active)::after { content:""; position:absolute; bottom:-1px; width:100%; height:3px; border-radius:4px; background:var(--accent); }
.account { margin-left:auto; gap:9px; font-size:14px; min-width:0; }
.account span:nth-child(2) { max-width:130px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.initial { display:grid; place-items:center; background:var(--soft); border-radius:50%; width:34px; height:34px; color:var(--accent); font-weight:600; flex:none; }
small { display:block; color:var(--muted); font-size:12px; }
button { border:0; border-left:1px solid var(--edge); background:none; padding:2px 0 2px 15px; margin-left:6px; white-space:nowrap; color:var(--muted); font-size:13px; }
@media(max-width:880px) {
  .bar { flex-wrap:wrap; padding:12px 16px 0; gap:5px 10px; }
  nav { order:3; width:100%; justify-content:space-between; gap:8px; }
  nav a { height:44px; font-size:14px; }
}
@media(max-width:500px) {
  .logo { font-size:17px; gap:7px; } .logo svg { width:30px; }
  .initial { display:none; } .account span:nth-child(2) { max-width:92px; }
  nav a { font-size:clamp(12px,3.6vw,14px); }
}
</style>
