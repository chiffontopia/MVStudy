<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError } from "./api";
import { signIn } from "./session";
import PlatformMark from "./PlatformMark.vue";

const route = useRoute();
const router = useRouter();
const loginName = ref("");
const password = ref("");
const visible = ref(false);
const errorMessage = ref("");
const pending = ref(false);
const loginInput = ref<HTMLInputElement>();
const passwordInput = ref<HTMLInputElement>();

async function handleSubmit() {
  if (pending.value) return;
  if (!loginName.value.trim() || !password.value) {
    const missingLogin = !loginName.value.trim();
    errorMessage.value = missingLogin ? "请输入登录名。" : "请输入密码。";
    (missingLogin ? loginInput : passwordInput).value?.focus();
    return;
  }
  errorMessage.value = "";
  pending.value = true;
  try {
    await signIn(loginName.value.trim(), password.value);
    const next = route.query.redirect;
    await router.replace(typeof next === "string" && /^\/(?!\/)/.test(next) ? next : "/");
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : "登录失败，请稍后再试。";
  } finally {
    pending.value = false;
  }
}
</script>
<template>
  <main class="login">
    <section class="mv-card">
      <PlatformMark />
      <h1>机器视觉智慧学习平台</h1>
      <form novalidate @submit.prevent="handleSubmit" @input="errorMessage = ''">
        <label for="login">登录名</label>
        <input id="login" ref="loginInput" v-model="loginName" name="login" autocomplete="username" required />
        <label for="password">密码</label>
        <div class="password">
          <input id="password" ref="passwordInput" v-model="password" name="password" :type="visible ? 'text' : 'password'"
            autocomplete="current-password" required />
          <button type="button" :aria-label="visible ? '隐藏密码' : '显示密码'" :title="visible ? '隐藏密码' : '显示密码'"
            :aria-pressed="visible" @click="visible = !visible">
            <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true">
              <path d="M2 12Q6 5 12 5t10 7q-4 7-10 7T2 12Z"/><circle cx="12" cy="12" r="3"/>
              <path v-if="visible" d="M3 3l18 18" stroke="white" stroke-width="4"/><path v-if="visible" d="M3 3l18 18"/>
            </svg>
          </button>
        </div>
        <p v-if="errorMessage" id="login-error" role="alert">{{ errorMessage }}</p>
        <button type="submit" class="mv-btn primary" :disabled="pending">{{ pending ? "正在登录…" : "登录" }}</button>
      </form>
    </section>
  </main>
</template>

<style scoped>
.login { min-height:100vh; min-height:100dvh; display:grid; place-items:center; padding:20px;
  background:radial-gradient(ellipse at 50% 16%,#e4edff,transparent 68%), #f4f7fb; }
section { width:min(100%,410px); padding:clamp(24px,6vw,40px); border-radius:18px; box-shadow:0 14px 42px #2544710e; }
.platform-mark { display:block; width:48px; margin:0 auto 18px; }
h1 { font-size:22px; text-align:center; margin-bottom:30px; }
label { display:block; font-size:14px; font-weight:600; margin:18px 0 7px; }
input { width:100%; height:44px; font-size:16px; }
.password { position:relative; }
.password input { padding-right:48px; }
.password input::-ms-reveal { display:none; }
.password button { display:grid; place-items:center; position:absolute; top:0; right:0; width:44px; height:44px; border:none; background:none; color:var(--muted); }
.password button:hover { color:var(--accent); }
.mv-btn { margin-top:26px; width:100%; min-height:44px; font-size:16px; }
[role="alert"] { margin-top:12px; font-size:14px; color:var(--danger); }
</style>
