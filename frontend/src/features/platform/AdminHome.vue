<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import HomeMetrics from "./HomeMetrics.vue";
import { loadHealth, type AdminHomeMetrics, type HealthView } from "./api";
import { currentActor } from "./session";

defineProps<{ data: AdminHomeMetrics | null }>();

const health = ref<HealthView>({ kind: "loading" });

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
      .map((item) => item.name === "runner" ? "实验调度器" : item.name === "database" ? "数据库" : item.name);
    return {
      tone: "warn",
      title: "部分服务异常",
      detail: bad.length ? `异常服务：${bad.join("、")}` : "部分服务暂时不可用。",
    };
  }
  if (view.kind === "down") {
    return {
      tone: "danger",
      title: "服务未就绪（HTTP 503）",
      detail: "请检查数据库连接与后端日志。",
    };
  }
  if (view.kind === "forbidden") {
    return {
      tone: "neutral",
      title: "无权限查看健康状态",
      detail: "请在「角色权限」中开通「查看服务状态」。",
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
  <HomeMetrics v-if="data" class="admin-metrics" :items="[
    {label: '平台用户', value: data.user_count, icon: 'people', to: currentActor?.permissions.includes('admin.users') ? '/admin/users' : undefined},
    {label: '课程案例', value: data.case_count, icon: 'courses', to: currentActor?.permissions.includes('case.read') ? '/cases' : undefined},
    {label: '排队或运行中', value: data.running_runs, icon: 'run'},
    {label: '未截止任务', value: data.open_assignments, icon: 'time'},
  ]" />
  <section class="mv-card">
    <div class="section-head"><h2>服务健康</h2></div>
    <div class="health" :class="healthDisplay.tone" role="status">
      <strong>{{ healthDisplay.title }}</strong>
      <span v-if="healthDisplay.detail">{{ healthDisplay.detail }}</span>
    </div>
  </section>
</template>

<style scoped>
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
