<script setup lang="ts">
const icons = {
  courses: 'M3 5q4-2 9 0 5-2 9 0v15q-5-2-9 0-5-2-9 0ZM12 5v15',
  tasks: 'M8 5H5v16h14V5h-3M8 3h8v4H8ZM8 13l3 3 5-6',
  people: 'M16 21v-2a5 5 0 0 0-5-5H8a5 5 0 0 0-5 5v2M13.5 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM17 4a4 4 0 0 1 0 7m1 4q3 1 3 6',
  time: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
  run: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM10 8l6 4-6 4Z',
};
defineProps<{ items: { label: string; value: number; icon: keyof typeof icons; to?: string }[] }>();
</script>
<template>
  <div class="metrics">
    <component v-for="item in items" :key="item.label" :is="item.to ? 'RouterLink' : 'div'" :to="item.to" class="metric mv-card">
      <span class="label">{{ item.label }}</span><span class="value">{{ item.value }}</span>
      <svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" aria-hidden="true">
        <path :d="icons[item.icon]" />
      </svg>
    </component>
  </div>
</template>
