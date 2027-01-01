<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ChatError, deleteConversation, getConversation, listConversations, renameConversation, streamTurn, type Conversation, type Transcript } from "./api";

const props = defineProps<{ chat: string }>();
const router = useRouter();
const items = ref<Conversation[]>([]);
const current = ref<Transcript>();
const draft = ref("");
const loading = ref(false);
const sending = ref(false);
const historyOpen = ref(false);
const historyToggle = ref<HTMLButtonElement>();
const historyBack = ref<HTMLButtonElement>();
const historyError = ref("");
const notice = ref("");
const edit = ref<"rename" | "delete">();
const title = ref("");
const titleInput = ref<HTMLInputElement>();
const editing = ref(false);
const messageArea = ref<HTMLElement>();
const textarea = ref<HTMLTextAreaElement>();
const owner = new AbortController();
let view = new AbortController();
let historyVersion = 0;
let attempt: { turn_id: string; message: string } | undefined;
onBeforeUnmount(() => { owner.abort(); view.abort(); });

const link = (chat: string) => ({ path: "/assistant", query: { chat } });
const failure = (error: unknown) => error instanceof ChatError ? error.message : "无法连接服务，请重试。";

async function setHistory(open: boolean) {
  if (historyOpen.value === open) return;
  historyOpen.value = open;
  await nextTick();
  (open ? historyBack : historyToggle).value?.focus();
}

async function refreshHistory() {
  const version = ++historyVersion;
  historyError.value = "";
  try {
    const result = await listConversations(owner.signal);
    if (!owner.signal.aborted && version === historyVersion) items.value = result.items;
  } catch (error) {
    if (!owner.signal.aborted && version === historyVersion) historyError.value = failure(error);
  }
}

async function refreshChat(chat: string, signal: AbortSignal) {
  loading.value = true;
  try {
    const result = await getConversation(chat, signal);
    if (!signal.aborted) {
      current.value = result;
      await nextTick();
      if (!signal.aborted && messageArea.value) messageArea.value.scrollTop = messageArea.value.scrollHeight;
    }
  } catch (error) {
    if (!signal.aborted) notice.value = failure(error);
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}

watch(() => props.chat, (chat) => {
  view.abort();
  view = new AbortController();
  current.value = undefined;
  loading.value = false;
  sending.value = false;
  historyOpen.value = false;
  notice.value = draft.value = "";
  edit.value = undefined;
  editing.value = false;
  attempt = undefined;
  if (chat !== "new") void refreshChat(chat, view.signal);
}, { immediate: true });

void refreshHistory();

async function openRename() {
  const saved = current.value;
  if (!saved) return;
  title.value = saved.title;
  edit.value = "rename";
  await nextTick();
  titleInput.value?.select();
}

async function saveEdit() {
  const saved = current.value;
  const operation = edit.value;
  const { signal } = view;
  if (!saved || !operation || editing.value || (operation === "rename" && !title.value.trim())) return;
  editing.value = true;
  notice.value = "";
  try {
    if (operation === "rename") {
      const updated = await renameConversation(saved.conversation_id, title.value.trim(), signal);
      if (!signal.aborted) current.value = { ...saved, ...updated };
    } else {
      await deleteConversation(saved.conversation_id, signal);
      if (!signal.aborted) {
        items.value = items.value.filter(item => item.conversation_id !== saved.conversation_id);
        await router.replace(link("new"));
      }
    }
    if (!owner.signal.aborted) await refreshHistory();
    if (!signal.aborted) edit.value = undefined;
  } catch (error) {
    if (!signal.aborted) notice.value = failure(error);
  } finally {
    if (!signal.aborted) editing.value = false;
  }
}

async function send() {
  const message = draft.value.trim();
  if (!message || sending.value || edit.value || (props.chat !== "new" && !current.value)) return;
  const { signal } = view;
  let id: string | undefined;
  notice.value = "";
  sending.value = true;
  if (attempt?.message !== message) attempt = { turn_id: crypto.randomUUID(), message };
  try {
    await streamTurn({
      ...attempt, ...(props.chat === "new" ? {} : { conversation_id: props.chat }),
    }, signal, started => { id = started; });
  } catch (error) {
    if (signal.aborted) return;
    notice.value = failure(error);
    if (error instanceof ChatError) id ??= error.conversation;
  } finally {
    if (!signal.aborted) sending.value = false;
  }
  if (signal.aborted || !id) return;
  draft.value = "";
  attempt = undefined;
  if (props.chat === "new") {
    const message = notice.value;
    await router.replace(link(id));
    // The route watcher clears old messages; retain an error from the just-accepted turn.
    if (!owner.signal.aborted && props.chat === id) notice.value = message;
  } else {
    await refreshChat(id, signal);
  }
  if (!owner.signal.aborted) {
    await refreshHistory();
    textarea.value?.focus();
  }
}
</script>

<template>
  <main class="mv-page chat-shell" :class="{ 'history-open': historyOpen }">
    <aside id="chat-history" class="chat-history" aria-label="会话历史" @keydown.esc="setHistory(false)">
      <header class="history-header">
        <h2>会话历史</h2>
        <button ref="historyBack" class="mv-btn narrow" type="button" @click="setHistory(false)">返回</button>
      </header>
      <RouterLink class="mv-btn new-chat" :to="link('new')" @click="setHistory(false)">
        <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>
        新对话
      </RouterLink>
      <div v-if="historyError" role="alert" class="chat-side-error">
        {{ historyError }}
        <button class="mv-btn" type="button" @click="refreshHistory">重试</button>
      </div>
      <p v-else-if="!items.length" class="chat-quiet">暂无会话</p>
      <nav v-else class="chat-list" aria-label="我的会话">
        <RouterLink v-for="item in items" :key="item.conversation_id" :to="link(item.conversation_id)"
                    :aria-current="chat === item.conversation_id ? 'page' : false"
                    :class="{ selected: chat === item.conversation_id }" :title="item.title"
                    @click="setHistory(false)">
          {{ item.title }}
        </RouterLink>
      </nav>
    </aside>
    <section class="chat-main" aria-label="智能助教">
      <header class="chat-header">
        <h1>{{ current?.title ?? "智能助教" }}</h1>
        <button ref="historyToggle" class="mv-btn narrow" type="button" aria-controls="chat-history"
                :aria-expanded="historyOpen" @click="setHistory(true)">历史</button>
        <slot name="tools" />
        <div v-if="current && !edit" class="chat-header-actions">
          <button class="mv-btn" type="button" :disabled="sending" @click="openRename">改名</button>
          <button class="mv-btn" type="button" :disabled="sending" @click="edit = 'delete'">删除</button>
        </div>
        <form v-if="edit === 'rename'" class="chat-edit" aria-label="会话改名" @submit.prevent="saveEdit">
          <input ref="titleInput" v-model="title" aria-label="会话标题" maxlength="120" required>
          <button class="mv-btn primary" :disabled="editing || !title.trim()">保存</button>
          <button class="mv-btn" type="button" :disabled="editing" @click="edit = undefined">取消</button>
        </form>
        <div v-if="edit === 'delete'" class="chat-edit" role="group" aria-label="确认删除会话">
          <p>删除后无法恢复。</p>
          <button class="mv-btn danger" type="button" :disabled="editing" @click="saveEdit">确认删除</button>
          <button class="mv-btn" type="button" :disabled="editing" @click="edit = undefined">取消</button>
        </div>
      </header>
      <div ref="messageArea" class="chat-transcript" role="log" aria-label="对话消息" :aria-busy="loading">
        <div v-if="chat === 'new'" class="chat-welcome">
          <svg viewBox="0 0 48 48" width="48" height="48" fill="none" aria-hidden="true">
            <rect x="1" y="1" width="46" height="46" rx="15" fill="var(--soft)"/>
            <path d="M14 16h20v14H22l-5 4v-4h-3zM19 21h10m-10 4h7" stroke="var(--accent)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <h2>向助教提问</h2>
        </div>
        <p v-else-if="loading" class="chat-quiet">正在加载…</p>
        <article v-for="item in current?.messages" :key="item.message_id" class="chat-message" :class="item.role">
          <h2>{{ item.role === "user" ? "你" : "助教" }}</h2>
          <p v-if="item.content">{{ item.content }}</p>
          <p v-if="item.status === 'streaming'" class="chat-quiet">正在生成…</p>
          <p v-else-if="item.status === 'failed'" class="chat-quiet">回答未完成，可以继续提问。</p>
          <p v-else-if="item.status === 'stopped'" class="chat-quiet">已停止生成。</p>
        </article>
      </div>
      <form class="chat-compose" @submit.prevent="send">
        <p v-if="notice" role="alert" class="chat-alert">{{ notice }}</p>
        <div class="chat-input-row">
          <textarea ref="textarea" v-model="draft" aria-label="问题" placeholder="输入机器视觉课程问题"
                    maxlength="4000" rows="2" :readonly="sending" @keydown.ctrl.enter.prevent="send" />
          <button class="mv-btn primary" :disabled="sending || !!edit || !draft.trim() || (chat !== 'new' && !current)">
            {{ sending ? "回答中…" : "发送" }}
          </button>
        </div>
      </form>
    </section>
  </main>
</template>

<style scoped>
.chat-shell { display: grid; grid-template-columns: 248px minmax(0, 1fr); gap: 16px; min-height: min(650px, 90dvh); }
.chat-history, .chat-main { background: white; border: 1px solid var(--edge); border-radius: 14px; min-width: 0; }
.chat-history { padding: 18px 14px; }
.history-header, .chat-header { display: flex; align-items: center; gap: 12px; }
.history-header { justify-content: space-between; padding: 0 3px; margin-bottom: 14px; }
.history-header h2 { font-size: 16px; }
.new-chat { width: 100%; justify-content: flex-start; color: var(--accent); background: var(--soft); border-color: #d8e5ff; }
.chat-list { display: grid; gap: 3px; margin-top: 13px; max-height: 58dvh; overflow-y: auto; }
.chat-list a { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; padding: 8px 10px; border-radius: 7px; color: var(--ink); text-decoration: none; }
.chat-list a:hover, .chat-list a.selected { background: var(--soft); color: var(--accent); }
.chat-history .chat-quiet, .chat-side-error { padding: 13px 3px 0; font-size: 14px; }
.chat-main { display: grid; grid-template-rows: auto minmax(280px, 1fr) auto; overflow: hidden; }
.chat-header { border-bottom: 1px solid var(--edge); padding: 15px 22px; flex-wrap: wrap; }
.chat-header h1 { font-size: 19px; overflow-wrap: anywhere; margin-inline-end: auto; }
.chat-header-actions, .chat-edit { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.chat-header-actions .mv-btn { min-height: 34px; padding: 5px 12px; }
.chat-edit { flex-basis: 100%; }
.chat-edit input { flex: 1; }
.chat-edit .danger { color: var(--danger); border-color: #e5bcb9; }
.chat-transcript { display: flex; flex-direction: column; overflow: auto; max-height: 58dvh; padding: 24px clamp(16px, 4vw, 38px); gap: 22px; }
.chat-welcome { margin: auto; text-align: center; }
.chat-welcome h2 { margin-top: 9px; font-size: 21px; }
.chat-message { max-width: 88%; align-self: flex-start; }
.chat-message.user { align-self: flex-end; background: var(--soft); border-radius: 14px 14px 4px 14px; padding: 10px 15px; }
.chat-message h2 { font-size: 13px; font-weight: 600; color: var(--muted); margin-bottom: 3px; }
.chat-message p { white-space: pre-wrap; overflow-wrap: anywhere; }
.chat-quiet { color: var(--muted); }
.chat-compose { border-top: 1px solid var(--edge); padding: 14px clamp(14px, 4vw, 24px); }
.chat-alert, .chat-side-error { color: var(--danger); }
.chat-alert { margin-bottom: 8px; }
.chat-input-row { display: flex; align-items: flex-end; gap: 10px; }
.chat-input-row textarea { flex: 1; resize: vertical; max-height: 30dvh; }
.narrow { display: none; }
@media (max-width: 680px) {
  .chat-shell { grid-template-columns: minmax(0, 1fr); }
  .chat-shell:not(.history-open) .chat-history, .chat-shell.history-open .chat-main { display: none; }
  .chat-header h1 { flex-basis: 100%; }
  .chat-header-actions { margin-inline-start: auto; }
  .narrow { display: inline-flex; }
}
</style>
