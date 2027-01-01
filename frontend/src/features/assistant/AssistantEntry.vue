<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { currentActor } from "../platform";
import { AssistantPage } from "../review";
import ChatPage from "./ChatPage.vue";

const route = useRoute();
const chat = computed(() => {
  const query = route.query;
  return typeof query.chat === "string" && query.chat
    && !("tab" in query || "submission_id" in query || "file_id" in query)
    ? query.chat : null;
});
</script>

<template>
  <AssistantPage v-if="!chat" />
  <ChatPage v-else-if="currentActor" :key="currentActor.user_id" :chat="chat" />
  <main v-else class="mv-page">
    <RouterLink to="/login">重新登录</RouterLink>
  </main>
</template>
