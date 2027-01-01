<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import { useRoute } from "vue-router";
import { currentActor } from "../platform";
import { AssistantPage } from "../review";
import ChatTools from "./ChatTools.vue";

const ChatPage = defineAsyncComponent(() => import("./ChatPage.vue"));
const route = useRoute();
const legacy = computed(() => ["tab", "submission_id", "file_id"].some(key => key in route.query));
const source = computed(() => typeof route.query.chat === "string" && route.query.chat || undefined);
</script>

<template>
  <AssistantPage v-if="legacy">
    <template #heading-actions>
      <RouterLink class="mv-btn" :to="{ path: '/assistant', query: { chat: source } }">返回聊天</RouterLink>
    </template>
  </AssistantPage>
  <ChatPage v-else-if="currentActor" :key="currentActor.user_id" :chat="source ?? 'new'">
    <template #tools><ChatTools :chat="source" /></template>
  </ChatPage>
  <main v-else class="mv-page">
    <RouterLink to="/login">重新登录</RouterLink>
  </main>
</template>
