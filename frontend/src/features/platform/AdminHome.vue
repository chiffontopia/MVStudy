<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import { loadHealth, type AdminHomeMetrics, type HealthView } from "./api";
import { currentActor } from "./session";

defineProps<{ data: AdminHomeMetrics | null }>();

const health = ref<HealthView>({ kind: "loading" });

const canManageUsers = computed(
  () => currentActor.value?.permissions.includes("admin.users") ?? false,
);
const canManageRoles = computed(
  () => currentActor.value?.permissions.includes("admin.roles") ?? false,
);
const canReadCases = computed(
  () => currentActor.value?.permissions.includes("case.read") ?? false,
);

type Tone = "ok" | "warn" | "danger" | "neutral";
type HealthDisplay = { tone: Tone; title: string; detail: string };

function describeHealth(view: HealthView): HealthDisplay {
  if (view.kind === "loading") {
    return { tone: "neutral", title: "正在检查服务状态…", detail: "" };
  }
  if (view.kind === "ok") {
    return { tone: "ok", title: "运行正常", detail: "数据库与调度器均可用。" };
  }
  if (view.kind === "degraded") {
    const bad = view.services
      .filter((item) => item.status !== "ok")
      .map((item) => item.name);
    return {
      tone: "warn",
      title: "部分服务异常",
      detail: bad.length ? `异常服务：${bad.join("、")}` : "整体状态为 degraded。",
    };
  }
  if (view.kind === "down") {
    return {
      tone: "danger",
      title: "服务未就绪（HTTP 503）",
      detail: "健康接口返回 down，请检查数据库连接与后端日志。",
    };
  }
  if (view.kind === "forbidden") {
    return {
      tone: "neutral",
      title: "无权限查看健康状态",
      detail: "管理员角色需要 admin.health 权限，请到「角色权限」页勾选并保存。",
    };
  }
  return { tone: "neutral", title: "状态未知", detail: view.reason };
}

const healthDisplay = computed(() => describeHealth(health.value));

onMounted(async () => {
  health.value = await loadHealth();
});
</script>

<template>
  <section v-if="data" class="card">
    <h2>平台概况</h2>
    <div class="metrics">
      <div class="metric">
        <span class="value">{{ data.user_count }}</span>
        <span class="label">用户数</span>
        <span class="hint">平台账号总数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.case_count }}</span>
        <span class="label">案例数</span>
        <span class="hint">当前可读案例数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.running_runs }}</span>
        <span class="label">运行中实验</span>
        <span class="hint">排队中与运行中的次数</span>
      </div>
      <div class="metric">
        <span class="value">{{ data.open_assignments }}</span>
        <span class="label">未截止任务</span>
        <span class="hint">已发布且尚未到截止时间</span>
      </div>
    </div>

    <div v-if="canManageUsers || canManageRoles || canReadCases" class="links">
      <RouterLink v-if="canManageUsers" to="/admin/users">用户管理</RouterLink>
      <RouterLink v-if="canManageRoles" to="/admin/roles">角色权限</RouterLink>
      <RouterLink v-if="canReadCases" to="/cases">课程案例</RouterLink>
    </div>
  </section>

  <section class="card">
    <h2>服务健康</h2>
    <div class="health" :class="healthDisplay.tone">
      <strong>{{ healthDisplay.title }}</strong>
      <span v-if="healthDisplay.detail">{{ healthDisplay.detail }}</span>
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
.health {
  padding: 12px 14px;
  border: 1px solid;
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.7;
}
.health strong {
  display: block;
  font-size: 14px;
}
.health.ok {
  border-color: #abefc6;
  background: #ecfdf3;
  color: #067647;
}
.health.warn {
  border-color: #fedf89;
  background: #fffaeb;
  color: #b54708;
}
.health.danger {
  border-color: #fecdca;
  background: #fef3f2;
  color: #b42318;
}
.health.neutral {
  border-color: #d0d5dd;
  background: #f9fafb;
  color: #475467;
}
</style>
