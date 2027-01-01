import { ref } from "vue";
import { ChatError, confirmAction, getAction, prepareAction, type ActionLink, type Message, type PreparedAction, type RunSelection, type RunTarget } from "./api";

const detail = (error: unknown) => error instanceof ChatError ? error.message : "无法连接实验服务。";

export function useRunActions() {
  const accepted = ref<Record<string, ActionLink>>({});
  const pending = ref<Record<string, PreparedAction>>({});
  const errors = ref<Record<string, string>>({});
  const busy = ref<Record<string, boolean>>({});
  const receipts = new Map<string, string>();
  const receiptKey = (conversation: string, run: string) => conversation + "/" + run;

  function target(conversation: string, run: string): RunTarget {
    const receipt = receipts.get(receiptKey(conversation, run));
    return { run_id: run, ...(receipt ? { receipt } : {}) };
  }

  function link(message: Message, includePrepared = true): ActionLink | undefined {
    const saved = accepted.value[message.message_id];
    if (saved) return saved;
    const original = pending.value[message.message_id];
    if (message.action_id && (message.run_id || includePrepared)) return { action_id: message.action_id, run_id: message.run_id ?? null };
    if (original) return { action_id: original.action_id, run_id: null };
  }

  function record(messageId: string, value: ActionLink) {
    if (!value.run_id) return;
    // Pick only the durable association; the receipt stays in its separate in-memory store.
    accepted.value[messageId] = { action_id: value.action_id, run_id: value.run_id };
    delete pending.value[messageId];
    delete errors.value[messageId];
  }

  function forget() {
    receipts.clear();
    accepted.value = {};
    pending.value = {};
    errors.value = {};
  }

  async function check(messageId: string, actionId: string, signal: AbortSignal) {
    const status = await getAction(actionId, signal);
    if (!signal.aborted) record(messageId, status);
    return status;
  }

  async function verify(messageId: string, actionId: string, signal: AbortSignal) {
    if (busy.value[messageId]) return;
    busy.value[messageId] = true;
    delete errors.value[messageId];
    try { await check(messageId, actionId, signal); }
    catch (error) { if (!signal.aborted) errors.value[messageId] = detail(error); }
    finally { delete busy.value[messageId]; }
  }

  async function submit(conversation: string, messageId: string, prepared: PreparedAction, signal: AbortSignal) {
    pending.value[messageId] = prepared;
    try {
      const result = await confirmAction(prepared, signal);
      if (signal.aborted) return;
      if (result.receipt) receipts.set(receiptKey(conversation, result.run_id), result.receipt);
      record(messageId, result);
    } catch (error) {
      if (signal.aborted) return;
      // Even a failed HTTP response may follow a commit; only the original action can settle it.
      let status;
      try { status = await check(messageId, prepared.action_id, signal); } catch { /* Unknown outcome. */ }
      if (signal.aborted || status?.run_id) return;
      if (status && error instanceof ChatError && error.status && error.status < 500) {
        delete pending.value[messageId];
        errors.value[messageId] = detail(error);
      }
    }
  }

  async function start(selection: RunSelection, signal: AbortSignal) {
    const { message_id: id, conversation_id: conversation } = selection;
    if (busy.value[id] || pending.value[id] || accepted.value[id]) return;
    busy.value[id] = true;
    delete errors.value[id];
    try {
      let prepared;
      try { prepared = await prepareAction(selection, signal); }
      catch (error) {
        if (signal.aborted) return;
        if (!(error instanceof ChatError) || !error.action) throw error;
        if (error.action.run_id) { record(id, error.action); return; }
        prepared = await prepareAction(selection, signal, error.action);
      }
      if (!signal.aborted) await submit(conversation, id, prepared, signal);
    } catch (error) {
      if (!signal.aborted) errors.value[id] = detail(error);
    } finally { delete busy.value[id]; }
  }

  async function retry(conversation: string, messageId: string, signal: AbortSignal) {
    const original = pending.value[messageId];
    if (!original || busy.value[messageId]) return;
    busy.value[messageId] = true;
    delete errors.value[messageId];
    try { await submit(conversation, messageId, original, signal); }
    finally { delete busy.value[messageId]; }
  }

  return { link, target, forget, pending, busy, errors, start, verify, retry };
}
