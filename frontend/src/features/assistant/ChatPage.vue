<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError, caseSourceAnchor, listCases, readCase } from "../cases";
import { currentActor } from "../platform";
import { ChatError, deleteConversation, getConversation, listConversations, renameConversation, stopTurn, streamTurn, toolLabels, toolStatuses, type ToolProgress, type CaseReference, type CaseSelection, type Citation, type ChatInput, type Conversation, type EvidenceNotice, type Measurement, type Message, type RunComparisonResult, type RunSelection, type Transcript } from "./api";
import ExperimentDraftCard from "./ExperimentDraftCard.vue";
import ExperimentDraftPanel from "./ExperimentDraftPanel.vue";
import ExperimentRunCard from "./ExperimentRunCard.vue";
import RunMeasurement from "./RunMeasurement.vue";
import RunComparison from "./RunComparison.vue";
import RunConfirmation from "./RunConfirmation.vue";
import { confirmationCandidate, useExperimentDraft, type Draft } from "./experimentDraft";
import { useRunActions } from "./runActions";
import { renderReply } from "./replyMarkdown";

const props = defineProps<{ chat: string }>();
const router = useRouter();
const route = useRoute();
const items = ref<Conversation[]>([]);
const current = ref<Transcript>();
const draft = ref("");
const loading = ref(false);
const sending = ref(false);
const stopping = ref(false);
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
const casePicker = ref<HTMLSelectElement>();
const picks = ref<CaseReference[]>([]);
const caseOptions = ref<CaseReference[]>([]);
const caseListFailed = ref(false);
const preselecting = ref(false);
const canReadCases = computed(() => currentActor.value?.permissions.includes("case.read"));
const canRun = computed(() => !!currentActor.value?.permissions.includes("run.create") && !!canReadCases.value);
const experiments = useExperimentDraft();
const { drafts: experimentCards, active: activeExperiment, panel: experimentPanel, panelKey: experimentPanelKey } = experiments;
const runActions = useRunActions();
const { pending: runPending, busy: runBusy, errors: runErrors } = runActions;
const confirmation = ref<{ draft: Draft; selection: RunSelection; revision: number }>();
const liveCases = ref<Record<string, CaseReference[]>>({});
const sources = ref<Record<string, Citation[]>>({});
const caseNotices = ref<Record<string, EvidenceNotice[]>>({});
const toolProgress = ref<Record<string, ToolProgress[]>>({});
const measurements = ref<Record<string, Measurement>>({});
const comparisons = ref<Record<string, RunComparisonResult>>({});
const comparisonPicks = ref<Measurement[]>([]);
const comparisonOpen = ref(false);
const comparisonToggle = ref<HTMLButtonElement>();
const comparisonHeading = ref<HTMLElement>();
const comparisonTargets = computed(() => {
  const conversation = current.value?.conversation_id;
  return conversation && comparisonPicks.value.length === 2
    ? comparisonPicks.value.map(item => runActions.target(conversation, item.run_id)) : undefined;
});
const activeMessage = computed(() => current.value?.messages.find(item => item.status === "streaming"));
const owner = new AbortController();
let view = new AbortController();
let historyVersion = 0;
let attempt: ChatInput | undefined;
onBeforeUnmount(() => { owner.abort(); view.abort(); experiments.reset(); });

const link = (chat: string) => ({ path: "/assistant", query: { chat } });
const failure = (error: unknown) => error instanceof ChatError ? error.message : "无法连接服务，请重试。";
const noticeText = { missing: "课程材料缺失", no_match: "未找到相关摘录", no_material: "没有可用的课程材料", budget: "摘录超出本轮用量" };
const versionLabel = (item: CaseReference) => item.title + " v" + item.version;
const sameCase = (left: CaseSelection, right: CaseSelection) => left.case_id === right.case_id && left.version === right.version;
const sourcePath = (item: CaseReference, hash?: string) => ({
  name: "case-detail", params: { caseId: item.case_id, version: item.version }, hash,
});

function progressLabels(turnId: string, streaming: boolean) {
  const groups = new Map<string, { label: string; status: string; count: number }>();
  for (const { tool, status } of toolProgress.value[turnId] ?? []) {
    if (!streaming && status === "running") continue;
    const key = tool + "/" + status;
    const group = groups.get(key) ?? { label: toolLabels[tool], status: toolStatuses[status], count: 0 };
    group.count++;
    groups.set(key, group);
  }
  return [...groups.values()].map(({ label, status, count }) =>
    label + " · " + (count > 1 ? count + " 项" : "") + status);
}

function runLink(item: Message) {
  return canReadCases.value ? runActions.link(item, !experimentCards.value[item.message_id]) : undefined;
}

function clearComparison() {
  comparisons.value = {};
  comparisonPicks.value = [];
  comparisonOpen.value = false;
}

function comparisonSlot(runId: string) {
  return ["A", "B"][comparisonPicks.value.findIndex(item => item.run_id === runId)];
}

function pickComparison(item: Measurement) {
  if (comparisonSlot(item.run_id)) {
    comparisonPicks.value = comparisonPicks.value.filter(pick => pick.run_id !== item.run_id);
    comparisonOpen.value = false;
  } else if (comparisonPicks.value.length < 2) comparisonPicks.value.push(item);
}

async function toggleComparison(open: boolean) {
  comparisonOpen.value = open;
  await nextTick();
  (open ? comparisonHeading.value : comparisonToggle.value)?.focus();
}

function candidate(item: Draft) {
  if (!current.value || sending.value || activeMessage.value || runBusy.value[item.messageId]) return;
  return confirmationCandidate(item, current.value.conversation_id, canRun.value);
}

function reviewRun(item: Draft) {
  const selection = candidate(item);
  if (selection) confirmation.value = { draft: item, selection, revision: item.revision };
}

async function confirmRun() {
  const selected = confirmation.value;
  if (!selected || runBusy.value[selected.draft.messageId]) return;
  const signal = view.signal;
  if (!candidate(selected.draft) || selected.draft.revision !== selected.revision) {
    confirmation.value = undefined;
    notice.value = "方案已更新，请重新核对。";
    return;
  }
  await runActions.start(selected.selection, signal);
  if (signal.aborted) return;
  confirmation.value = undefined;
  const message = current.value?.messages.find(item => item.message_id === selected.draft.messageId);
  if (message && runLink(message)) experimentPanelKey.value = "";
}

async function refreshCases() {
  caseListFailed.value = false;
  try {
    const result = await listCases();
    if (!owner.signal.aborted) caseOptions.value = result.items;
  } catch {
    if (!owner.signal.aborted) caseListFailed.value = true;
  }
}

async function preselect(caseId: unknown, rawVersion: unknown, signal: AbortSignal) {
  const version = Number(rawVersion);
  if (typeof caseId !== "string" || typeof rawVersion !== "string" || !Number.isInteger(version) || version < 1) return;
  preselecting.value = true;
  try {
    const item = await readCase(caseId, version);
    if (!signal.aborted) picks.value = [item];
  } catch (error) {
    if (!signal.aborted) notice.value = error instanceof ApiError ? error.message : failure(error);
  } finally {
    if (!signal.aborted) preselecting.value = false;
  }
}

function addCase(event: Event) {
  const select = event.target as HTMLSelectElement;
  const item = caseOptions.value.find(item => item.case_id === select.value);
  if (item && picks.value.length < 3 && !picks.value.some(pick => pick.case_id === item.case_id)) {
    if (activeExperiment.value && !sameCase(activeExperiment.value.selection, item)) experiments.clearContext();
    picks.value.push(item);
    attempt = undefined;
  }
  select.value = "";
}

async function removeCase(caseId: string) {
  picks.value = picks.value.filter(item => item.case_id !== caseId);
  attempt = undefined;
  await nextTick();
  (casePicker.value?.disabled ? textarea.value : casePicker.value ?? textarea.value)?.focus();
}

async function setHistory(open: boolean) {
  if (historyOpen.value === open) return;
  historyOpen.value = open;
  await nextTick();
  (open ? historyBack : historyToggle).value?.focus();
}

async function closeExperiment() {
  const id = experimentPanelKey.value;
  experimentPanelKey.value = "";
  await nextTick();
  document.getElementById("edit-draft-" + id)?.focus();
}

function referredExperiment(message: string): CaseReference | undefined {
  if (!/^(?:(?:请(?:你)?|帮我|麻烦)\s*)?(?:准备|做|跑|运行|启动)\s*(?:一下)?(?:这个|该|上面(?:的)?|刚才(?:的)?)实验[。！!\s]*$/.test(message)) return;
  const latest = current.value?.messages.slice().reverse().find(item => item.role === "assistant");
  if (!latest || latest.status !== "completed") return;
  const currentDraft = experimentCards.value[latest.message_id];
  if (currentDraft && currentDraft === activeExperiment.value) return { ...currentDraft.selection, title: currentDraft.title };
  const recommendations = sources.value[latest.turn_id] ?? [];
  const primary = recommendations.find(source => source.recommendation === "primary");
  if (primary && recommendations.every(source => sameCase(source, primary))) return primary;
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

function nearTail() {
  const area = messageArea.value;
  return !area || area.scrollHeight - area.scrollTop - area.clientHeight < 48;
}

async function scrollToTail(signal: AbortSignal) {
  await nextTick();
  if (!signal.aborted && messageArea.value) messageArea.value.scrollTop = messageArea.value.scrollHeight;
}

async function refreshChat(chat: string, signal: AbortSignal, quiet = false) {
  if (!quiet) loading.value = true;
  try {
    const result = await getConversation(chat, signal);
    if (!signal.aborted) {
      const follow = !current.value || nearTail();
      current.value = result;
      if (follow) await scrollToTail(signal);
    }
  } catch (error) {
    if (!signal.aborted) notice.value = failure(error);
  } finally {
    if (!signal.aborted && !quiet) loading.value = false;
  }
}

watch(() => [props.chat, route.query.case_id, route.query.version] as const, ([chat, caseId, version], previous) => {
  if (previous?.[0] === "new" && sending.value && current.value?.conversation_id === chat) return;
  view.abort();
  view = new AbortController();
  current.value = undefined;
  loading.value = false;
  sending.value = false;
  stopping.value = false;
  historyOpen.value = false;
  notice.value = draft.value = "";
  picks.value = [];
  liveCases.value = {};
  sources.value = {};
  caseNotices.value = {};
  toolProgress.value = {};
  measurements.value = {};
  clearComparison();
  confirmation.value = undefined;
  experiments.reset();
  preselecting.value = false;
  edit.value = undefined;
  editing.value = false;
  attempt = undefined;
  if (chat !== "new") void refreshChat(chat, view.signal);
  else if (canReadCases.value) void preselect(caseId, version, view.signal);
}, { immediate: true });

void refreshHistory();
watch(canReadCases, allowed => {
  if (allowed) void refreshCases();
  else { runActions.forget(); measurements.value = {}; clearComparison(); }
}, { immediate: true });

// A reopened stream may not have detected the previous browser disconnect yet.
watch([activeMessage, sending, stopping], ([active, busy, cancelling], _, onCleanup) => {
  if (!active || busy || cancelling || !current.value) return;
  const id = current.value.conversation_id;
  const poll = new AbortController();
  const signal = AbortSignal.any([view.signal, poll.signal]);
  const timer = window.setTimeout(async () => {
    if (!signal.aborted) await refreshChat(id, signal, true);
  }, 1500);
  onCleanup(() => { window.clearTimeout(timer); poll.abort(); });
});

async function stop() {
  const active = activeMessage.value;
  const saved = current.value;
  const { signal } = view;
  if (!active || !saved || stopping.value) return;
  stopping.value = true;
  try {
    await stopTurn(active.turn_id, signal);
    if (!signal.aborted && !sending.value) await refreshChat(saved.conversation_id, signal, true);
  } catch (error) {
    if (!signal.aborted) notice.value = failure(error);
  } finally {
    if (!signal.aborted) stopping.value = false;
  }
}

function handleEnter(event: KeyboardEvent) {
  if (event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  void send();
}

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
      if (!signal.aborted && current.value) current.value = { ...current.value, ...updated };
    } else {
      await deleteConversation(saved.conversation_id, signal);
      if (!signal.aborted) {
        view.abort();
        items.value = items.value.filter(item => item.conversation_id !== saved.conversation_id);
        current.value = undefined;
        // A first turn may still be on the new route while it is rendering.
        if (props.chat === "new") {
          view = new AbortController();
          sending.value = stopping.value = editing.value = false;
          edit.value = undefined;
          draft.value = "";
          picks.value = [];
          liveCases.value = {};
          sources.value = {};
          caseNotices.value = {};
          toolProgress.value = {};
          measurements.value = {};
          clearComparison();
          experiments.reset();
          attempt = undefined;
        }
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

async function send(prepare?: CaseReference, copy?: Draft, runId?: string) {
  const message = prepare ? "准备实验" : runId ? "请分析这次实验结果。" : draft.value.trim();
  if (!message || sending.value || activeMessage.value || loading.value || preselecting.value || edit.value || (props.chat !== "new" && !current.value)) return;
  const { signal } = view;
  let id: string | undefined;
  notice.value = "";
  comparisonOpen.value = false;
  sending.value = true;
  const selected = prepare ? [prepare] : runId ? [] : picks.value.slice();
  const inferred = !selected.length ? referredExperiment(message) : undefined;
  const startsNew = /(?:准备|启动|再做|另开).{0,24}实验|(?:做|跑|运行|启动).{0,8}(?:canny|坎尼)/i.test(message);
  if (prepare || inferred || startsNew || activeExperiment.value && selected.some(item => !sameCase(item, activeExperiment.value!.selection))) {
    experiments.clearContext();
  }
  const origin = activeExperiment.value;
  const selection = selected.map(({ case_id, version }) => ({ case_id, version }));
  const draftContext = prepare ? selection[0] : inferred ? { case_id: inferred.case_id, version: inferred.version }
    : !runId && origin ? experiments.snapshot(origin) : undefined;
  const conversation = current.value;
  const linked = !prepare && !selected.length && !inferred && conversation && (runId ? [runId] : conversation.messages
    .map(item => runLink(item)?.run_id).filter((id): id is string => !!id));
  const targets = !prepare && !runId && !inferred && comparisonTargets.value
    || (linked && linked.length === 1 ? [runActions.target(conversation!.conversation_id, linked[0])] : undefined);
  if (attempt?.message !== message || JSON.stringify(attempt.draft) !== JSON.stringify(draftContext)
      || JSON.stringify(attempt.targets) !== JSON.stringify(targets)) {
    attempt = { turn_id: crypto.randomUUID(), message, ...(selected.length ? { cases: selection } : {}),
      ...(draftContext ? { draft: draftContext } : {}), ...(targets ? { targets } : {}) };
  }
  const turnId = attempt.turn_id;
  let replyId: string | undefined;
  let entering: ReturnType<typeof router.replace> | undefined;
  try {
    await streamTurn({
      ...attempt, ...(props.chat === "new" ? {} : { conversation_id: props.chat }),
    }, signal, event => {
      if (signal.aborted) return;
      if (event.type === "started") {
        id = event.conversation;
        replyId = event.messageId;
        current.value ??= { conversation_id: id, title: message.replace(/\s+/g, " ").slice(0, 120), updated_at: "", messages: [] };
        current.value.messages.push(
          { message_id: turnId, turn_id: turnId, role: "user", content: message, status: "completed" },
          { message_id: replyId, turn_id: turnId, role: "assistant", content: "", status: "streaming" },
        );
        if (!runId) draft.value = "";
        if (selected.length) liveCases.value[turnId] = selected;
        if (!runId) picks.value = [];
        if (props.chat === "new") entering = router.replace(link(id)).catch(() => undefined);
        void scrollToTail(signal);
        void refreshHistory();
      } else {
        const item = current.value?.messages.find(item => item.message_id === replyId);
        if (!item) return;
        const follow = nearTail();
        if (event.type === "delta") item.content += event.text;
        else if (event.type === "tool") {
          const updates = toolProgress.value[turnId] ??= [];
          const existing = updates.findIndex(progress => progress.id === event.progress.id);
          if (event.progress.status === "running") {
            if (existing === -1) updates.push(event.progress);
          } else if (existing !== -1 && updates[existing].tool === event.progress.tool
                     && updates[existing].status === "running") updates[existing] = event.progress;
        }
        else if (event.type === "citation") (sources.value[turnId] ??= []).push(event.citation);
        else if (event.type === "measurement" && canReadCases.value) measurements.value[turnId] = event.measurement;
        else if (event.type === "comparison" && canReadCases.value) {
          comparisons.value[turnId] = event.result;
          comparisonPicks.value = event.result.items;
        }
        else if (event.type === "draft") {
          const previous = origin && current.value?.messages.find(message => message.message_id === origin.messageId);
          if (copy && "case" in event.proposal) experiments.fork(item.message_id, copy);
          else if (origin && previous && runLink(previous) && "params" in event.proposal) {
            if (origin === activeExperiment.value && origin.revision === event.proposal.base_revision) {
              experiments.receive(event.proposal, item.message_id, experiments.fork(item.message_id, origin));
            }
          } else experiments.receive(event.proposal, item.message_id, origin, (prepare ?? inferred)?.title);
          if ("case" in event.proposal) historyOpen.value = false;
        }
        else if (event.type === "completed") {
          item.status = event.status;
          if (event.notices.length) caseNotices.value[turnId] = event.notices;
        }
        if (follow) void scrollToTail(signal);
      }
    });
  } catch (error) {
    if (signal.aborted) return;
    notice.value = failure(error);
    if (error instanceof ChatError) id ??= error.conversation;
  }
  if (entering) await entering;
  if (signal.aborted) return;
  if (!id) {
    sending.value = false;
    return;
  }
  if (!runId) { draft.value = ""; picks.value = []; }
  attempt = undefined;
  if (props.chat === "new") {
    const message = notice.value;
    sending.value = false;
    await router.replace(link(id));
    // The route watcher clears old messages; retain an error from the just-accepted turn.
    if (!owner.signal.aborted && props.chat === id) notice.value = message;
  } else {
    await refreshChat(id, signal);
    if (!signal.aborted) sending.value = false;
  }
  if (!owner.signal.aborted && props.chat === id) {
    await refreshHistory();
    if (!owner.signal.aborted && props.chat === id && !experimentPanel.value) textarea.value?.focus();
  }
}
</script>

<template>
  <main class="mv-page chat-shell" :class="{ 'history-open': historyOpen, 'experiment-open': experimentPanel }">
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
          <button class="mv-btn" type="button" @click="edit = 'delete'">删除</button>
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
        <div v-if="chat === 'new' && !current" class="chat-welcome">
          <svg viewBox="0 0 48 48" width="48" height="48" fill="none" aria-hidden="true">
            <rect x="1" y="1" width="46" height="46" rx="15" fill="var(--soft)"/>
            <path d="M14 16h20v14H22l-5 4v-4h-3zM19 21h10m-10 4h7" stroke="var(--accent)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <h2>向助教提问</h2>
        </div>
        <p v-else-if="loading && !current" class="chat-quiet">正在加载…</p>
        <article v-for="item in current?.messages" :key="item.message_id" class="chat-message"
                 :class="[item.role, { 'has-comparison': item.role === 'assistant' && comparisons[item.turn_id] }]"
                 v-show="item.role === 'user' || item.status !== 'completed' || item.content || experimentCards[item.message_id] || runLink(item) || measurements[item.turn_id] || comparisons[item.turn_id]">
          <h2>{{ item.role === "user" ? "你" : "助教" }}</h2>
          <ul v-if="toolProgress[item.turn_id]?.length && item.role === 'assistant'" class="tool-progress"
              aria-label="查证进度" aria-live="polite">
            <li v-for="label in progressLabels(item.turn_id, item.status === 'streaming')" :key="label">{{ label }}</li>
          </ul>
          <div v-if="item.role === 'assistant' && item.content" class="chat-reply" v-html="renderReply(item.content)" />
          <p v-else-if="item.content">{{ item.content }}</p>
          <RunMeasurement v-if="item.role === 'assistant' && measurements[item.turn_id]" followup :result="measurements[item.turn_id]" />
          <RunComparison v-if="item.role === 'assistant' && comparisons[item.turn_id]" :conversation-id="current!.conversation_id"
            :result="comparisons[item.turn_id]" />
          <div v-if="item.role === 'user' && liveCases[item.turn_id]?.length" class="message-cases" aria-label="本条消息引用的案例">
            <span v-for="source in liveCases[item.turn_id]" :key="source.case_id" class="case-label">{{ versionLabel(source) }}</span>
          </div>
          <div v-else-if="item.role === 'user' && (item.referenced_case_ids?.length || item.referenced_cases?.length)"
               class="message-cases">
            <span class="chat-quiet">当前资料</span>
            <RouterLink v-for="source in item.referenced_cases" :key="source.case_id" class="case-label"
                        :to="sourcePath(source)" target="_blank" rel="noopener">{{ versionLabel(source) }}</RouterLink>
            <span v-if="(item.referenced_case_ids?.length ?? 0) > (item.referenced_cases?.length ?? 0)"
                  class="chat-quiet">有案例无法读取</span>
          </div>
          <nav v-if="item.role === 'assistant' && sources[item.turn_id]?.length" class="chat-citations" aria-label="课程依据">
            <div v-for="source in sources[item.turn_id]" :key="source.material_id" class="citation-entry">
              <RouterLink class="citation"
                        :to="sourcePath(source, '#' + caseSourceAnchor(source.material_id, source.section))"
                        target="_blank" rel="noopener">
              <span><span v-if="source.recommendation" class="recommendation">{{ source.recommendation === "primary" ? "主案例" : "辅助案例" }} · </span>{{ source.locator }}</span>
              <small :title="versionLabel(source)"><span class="case-title">{{ source.title }}</span><span class="case-version">v{{ source.version }}</span></small>
              <span v-if="source.recommendation" class="recommendation-reason">{{ source.recommendation_reason }}</span>
              </RouterLink>
              <button v-if="source.recommendation === 'primary' && canReadCases" class="mv-btn" type="button"
                      :disabled="sending || !!activeMessage" @click="send(source)">准备实验</button>
            </div>
          </nav>
          <ExperimentRunCard v-if="runLink(item)?.run_id" :target="runActions.target(current!.conversation_id, runLink(item)!.run_id!)"
            :conversation-id="current!.conversation_id" :can-analyze="!sending && !activeMessage"
            :comparison-slot="comparisonSlot(runLink(item)!.run_id!)" :can-pick-comparison="!sending && comparisonPicks.length < 2"
            @pick-comparison="pickComparison"
            :can-rerun="canRun && !sending && !activeMessage && !!experimentCards[item.message_id]"
            @analyze="send(undefined, undefined, runLink(item)!.run_id!)"
            @rerun="send({ ...experimentCards[item.message_id].selection, title: experimentCards[item.message_id].title }, experimentCards[item.message_id])" />
          <section v-else-if="runLink(item)" class="pending-run" aria-label="待核对的实验">
            <p role="status">{{ runBusy[item.message_id] ? '正在核对确认结果…' : '等待确认结果' }}</p>
            <p v-if="runErrors[item.message_id]" role="alert">{{ runErrors[item.message_id] }}</p>
            <button class="mv-btn" type="button" :disabled="runBusy[item.message_id]"
                    @click="runActions.verify(item.message_id, runLink(item)!.action_id, view.signal)">核对原方案</button>
            <button v-if="runPending[item.message_id] && canRun" class="mv-btn" type="button" :disabled="runBusy[item.message_id]"
                    @click="runActions.retry(current!.conversation_id, item.message_id, view.signal)">再次确认原方案</button>
          </section>
          <ExperimentDraftCard v-else-if="experimentCards[item.message_id]" :draft="experimentCards[item.message_id]"
            :expanded="experimentPanelKey === item.message_id" :can-run="canRun" :ready="!!candidate(experimentCards[item.message_id])"
            :action-error="runErrors[item.message_id]" @review="reviewRun(experimentCards[item.message_id])"
            @edit="experimentPanelKey === item.message_id ? closeExperiment() : experiments.open(item.message_id)"
            @apply="experiments.change(experimentCards[item.message_id], experimentCards[item.message_id].suggestion!.params)" />
          <p v-for="entry in caseNotices[item.turn_id]" :key="entry.case_id" class="chat-quiet case-notice">
            {{ entry.title }}：{{ noticeText[entry.reason] }}
          </p>
          <p v-if="item.status === 'streaming' && !toolProgress[item.turn_id]?.some(tool => tool.status === 'running')" class="chat-quiet">正在生成…</p>
          <p v-else-if="item.status === 'failed'" class="chat-quiet">回答未完成，可以继续提问。</p>
          <p v-else-if="item.status === 'stopped'" class="chat-quiet">已停止生成。</p>
        </article>
        <div v-if="comparisonOpen && comparisonTargets && current" ref="comparisonHeading" tabindex="-1" class="comparison-panel">
          <RunComparison :conversation-id="current.conversation_id" :targets="comparisonTargets"
            :size="comparisonPicks[0].size.width === comparisonPicks[1].size.width &&
              comparisonPicks[0].size.height === comparisonPicks[1].size.height ? comparisonPicks[0].size : undefined"
            @swap="comparisonPicks = [...comparisonPicks].reverse()" @close="toggleComparison(false)" />
        </div>
      </div>
      <form class="chat-compose" @submit.prevent="send()">
        <p v-if="notice" role="alert" class="chat-alert">
          {{ notice }}
          <button v-if="chat !== 'new' && !current" type="button" class="mv-btn"
                  @click="notice = ''; refreshChat(chat, view.signal)">重新加载</button>
        </p>
        <div v-if="canReadCases && comparisonPicks.length" class="case-compose" aria-label="对比选项">
          <button v-for="(pick, i) in comparisonPicks" :key="pick.run_id" class="case-label remove-case"
                  type="button" :title="pick.run_id" :aria-label="`移除 ${i ? 'B' : 'A'} 对比项`" :disabled="sending"
                  @click="pickComparison(pick)">{{ i ? 'B' : 'A · 基准' }} <span aria-hidden="true">×</span></button>
          <span v-if="!comparisonTargets" class="chat-quiet">再选一项作为 B</span>
          <button v-else ref="comparisonToggle" class="mv-btn" type="button" :aria-expanded="comparisonOpen" :disabled="sending"
                  @click="toggleComparison(!comparisonOpen)">查看对比</button>
        </div>
        <div v-if="canReadCases" class="case-compose">
          <select v-if="!caseListFailed" ref="casePicker" aria-label="引用案例" value=""
                  :disabled="sending || !!activeMessage || preselecting || picks.length >= 3 || !caseOptions.length"
                  @change="addCase">
            <option value="" disabled>＋ 引用案例</option>
            <option v-for="item in caseOptions" :key="item.case_id" :value="item.case_id"
                    :disabled="picks.some(pick => pick.case_id === item.case_id)">{{ versionLabel(item) }}</option>
          </select>
          <button v-else type="button" class="mv-btn" @click="refreshCases">重试加载案例</button>
          <button v-for="item in picks" :key="item.case_id" class="case-label remove-case"
                  :aria-label="'移除 ' + versionLabel(item)" type="button" :disabled="sending"
                  @click="removeCase(item.case_id)">
            <span class="case-title" :title="item.title">{{ item.title }}</span><span class="case-version">v{{ item.version }}</span><span aria-hidden="true">×</span>
          </button>
          <button v-if="picks.length === 1" type="button" class="mv-btn" :disabled="sending || !!activeMessage"
                  @click="send(picks[0])">准备实验</button>
          <button v-if="activeExperiment" type="button" class="case-label remove-case" aria-label="清除当前实验上下文"
                  @click="experiments.clearContext()">
            <span class="case-title">实验 · {{ activeExperiment.title }}</span><span aria-hidden="true">×</span>
          </button>
        </div>
        <div class="chat-input-row">
          <textarea ref="textarea" v-model="draft" aria-label="问题" placeholder="输入机器视觉课程问题"
                    maxlength="4000" rows="2" :readonly="sending" @keydown.enter="handleEnter" />
          <button v-if="activeMessage" class="mv-btn" type="button" :disabled="stopping" @click="stop">
            {{ stopping ? "停止中…" : "停止生成" }}
          </button>
          <button v-else class="mv-btn primary" :disabled="sending || loading || preselecting || !!edit || !draft.trim() || (chat !== 'new' && !current)">
            {{ sending ? "发送中…" : "发送" }}
          </button>
        </div>
      </form>
    </section>
    <ExperimentDraftPanel v-if="experimentPanel" :key="experimentPanel.messageId" :draft="experimentPanel" :can-run="canRun"
      :ready="!!candidate(experimentPanel)" :action-error="runErrors[experimentPanel.messageId]" @review="reviewRun(experimentPanel)"
      @close="closeExperiment" @choose="experiments.choose(experimentPanel, $event)"
      @change="experiments.change(experimentPanel, $event)" @image="experiments.setImage(experimentPanel, $event)"
      @retry="experiments.load(experimentPanel)" />
    <RunConfirmation v-if="confirmation" :draft="confirmation.draft" :selection="confirmation.selection"
      :busy="!!runBusy[confirmation.draft.messageId]" @close="confirmation = undefined" @confirm="confirmRun" />
  </main>
</template>

<style scoped>
.chat-shell { display: grid; grid-template-columns: 248px minmax(0, 1fr); gap: 16px; height: max(360px, calc(100dvh - 69px)); padding-block: 22px; }
.chat-shell.experiment-open { max-width: 1380px; grid-template-columns: minmax(160px, 214px) minmax(0, 1fr) minmax(258px, 314px); }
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
.chat-main { display: grid; grid-template: auto minmax(0, 1fr) auto / minmax(0, 1fr); overflow: hidden; }
.chat-header { border-bottom: 1px solid var(--edge); padding: 15px 22px; flex-wrap: wrap; }
.chat-header h1 { font-size: 19px; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chat-header-actions, .chat-edit { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.chat-header-actions .mv-btn { min-height: 34px; padding: 5px 12px; }
.chat-edit { flex-basis: 100%; }
.chat-edit input { flex: 1; }
.chat-edit .danger { color: var(--danger); border-color: #e5bcb9; }
.chat-transcript { display: flex; flex-direction: column; overflow: auto; padding: 24px clamp(16px, 4vw, 38px); gap: 22px; }
.chat-welcome { margin: auto; text-align: center; }
.chat-welcome h2 { margin-top: 9px; font-size: 21px; }
.chat-message { max-width: 88%; align-self: flex-start; }
.chat-message.has-comparison { width: 100%; max-width: 100%; }
.chat-message :deep(.comparison) { margin-top: 10px; }
.comparison-panel { outline-offset: 4px; }
.chat-message.user { align-self: flex-end; background: var(--soft); border-radius: 14px 14px 4px 14px; padding: 10px 15px; }
.chat-message h2 { font-size: 13px; font-weight: 600; color: var(--muted); margin-bottom: 3px; }
.chat-message p { white-space: pre-wrap; overflow-wrap: anywhere; }
.pending-run { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-top: 8px; }
.pending-run p { flex-basis: 100%; }
.tool-progress { display: flex; flex-wrap: wrap; gap: 4px 12px; list-style: none; padding: 0; margin: 4px 0 10px; color: var(--muted); font-size: 13px; }
.chat-reply { overflow-wrap: anywhere; }
.chat-reply :deep(:is(p, ul, ol, pre, blockquote, table, .katex-display) + *) { margin-top: .65em; }
.chat-reply :deep(ul), .chat-reply :deep(ol) { padding-left: 1.45em; margin-block: .5em; }
.chat-reply :deep(pre) { overflow: auto; margin-bottom: 0; padding: 10px 12px; color: var(--ink); background: #f4f7fb; border: 1px solid var(--edge); border-radius: 8px; }
.chat-reply :deep(code) { font-family: Consolas, ui-monospace, monospace; }
.chat-reply :deep(.katex) { display: inline-block; max-width: 100%; overflow: auto hidden; vertical-align: middle; padding-block: .14em; }
.chat-reply :deep(.katex-display) { overflow: auto hidden; }
.chat-quiet { color: var(--muted); }
.chat-compose { border-top: 1px solid var(--edge); padding: 14px clamp(14px, 4vw, 24px); }
.chat-alert, .chat-side-error { color: var(--danger); }
.chat-alert { margin-bottom: 8px; }
.case-compose, .message-cases { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.case-compose { margin-bottom: 8px; }
.case-compose select { max-width: 100%; width: 9.5em; min-height: 34px; padding-block: 4px; }
.message-cases, .chat-citations, .case-notice { margin-top: 8px; }
.message-cases, .case-compose { font-size: 13px; }
.case-label { color: var(--accent); background: #f5f8fd; border: 1px solid #d8e5f6; border-radius: 7px; padding: 3px 8px; max-width: 100%; overflow-wrap: anywhere; }
.remove-case { display: inline-flex; align-items: center; gap: 8px; min-height: 30px; cursor: pointer; }
.case-title { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; min-width: 0; text-align: start; }
.case-version { flex: none; white-space: nowrap; }
.chat-citations { display: grid; gap: 5px; }
.citation-entry { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
.citation-entry .citation { flex: 1 1 190px; min-width: 0; }
.citation-entry .mv-btn, .case-compose .mv-btn { min-height: 32px; padding: 4px 9px; }
.citation { display: grid; gap: 2px; max-width: 100%; overflow-wrap: anywhere; border: 1px solid var(--edge); border-radius: 8px; padding: 6px 10px; color: var(--accent); text-decoration: none; }
.citation small, .case-notice { color: var(--muted); font-size: 12px; }
.recommendation { font-weight: 600; }
.recommendation-reason { color: var(--ink); font-size: 13px; }
.citation small { display: flex; align-items: baseline; gap: 5px; }
.citation:hover, .remove-case:hover { background: var(--soft); }
.citation:focus-visible, .remove-case:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.chat-input-row { display: flex; align-items: flex-end; gap: 10px; }
.chat-input-row textarea { flex: 1; resize: vertical; max-height: 30dvh; }
.chat-input-row .mv-btn { flex: none; }
.narrow { display: none; }
@media (max-width: 900px) {
  .chat-shell.experiment-open { grid-template-columns: minmax(0, 1fr); }
  .chat-shell.experiment-open .chat-history, .chat-shell.experiment-open .chat-main { display: none; }
}
@media (max-width: 680px) {
  .chat-shell { grid-template-columns: minmax(0, 1fr); height: max(340px, calc(100dvh - 94px)); padding-block: 12px; }
  .chat-message { max-width: 100%; }
  .chat-header { padding-inline: 14px; gap: 7px; }
  .chat-shell:not(.history-open) .chat-history, .chat-shell.history-open .chat-main { display: none; }
  .chat-header h1 { flex-basis: 100%; }
  .chat-header-actions { margin-inline-start: auto; }
  .narrow { display: inline-flex; }
}
</style>
