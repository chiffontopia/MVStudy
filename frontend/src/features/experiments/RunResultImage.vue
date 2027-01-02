<script setup lang="ts">
defineProps<{ src?: string; alt: string }>();
</script>

<template>
  <figure>
    <img v-if="src" :src="src" :alt="alt">
    <figcaption><slot /></figcaption>
  </figure>
</template>
