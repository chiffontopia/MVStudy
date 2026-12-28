<script setup lang="ts">
import { computed } from "vue";
import type { StudentHomeMetrics } from "./api";
import { currentActor } from "./session";
import HomeMetrics from "./HomeMetrics.vue";
import HomeTasks from "./HomeTasks.vue";

defineProps<{ data: StudentHomeMetrics }>();
const tasks = computed(() => currentActor.value?.permissions.includes("submission.write") ? "/student/assignments" : undefined);
</script>
<template>
  <HomeMetrics :items="[
    {label: '可学案例', value: data.case_count, icon: 'courses', to: currentActor?.permissions.includes('case.read') ? '/cases' : undefined},
    {label: '应交任务', value: data.assignment_count, icon: 'tasks', to: tasks},
    {label: '待交任务', value: data.to_submit, icon: 'time', to: tasks},
  ]" />
  <HomeTasks v-if="tasks" />
</template>
