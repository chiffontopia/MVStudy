import { getToken } from "../platform";
import type { ParamValue } from "../experiments";

export type Conversation = {
  conversation_id: string;
  title: string;
  updated_at: string;
};

export type Message = {
  message_id: string;
  turn_id: string;
  role: "user" | "assistant";
  content: string;
  status: "streaming" | "completed" | "stopped" | "failed";
  referenced_case_ids?: string[];
  referenced_cases?: CaseReference[];
  action_id?: string;
  run_id?: string | null;
};

export type CaseSelection = { case_id: string; version: number };
export type CaseReference = CaseSelection & { title: string };
export type Citation = CaseReference & {
  material_id: string; locator: string; section: number;
  recommendation?: "primary" | "support"; recommendation_reason?: string;
};
export type EvidenceNotice = CaseReference & { reason: "missing" | "no_match" | "no_material" | "budget" };
export type DraftSnapshot = CaseSelection & {
  revision: number; algorithm_id: string | null; algorithm_version: string | null; params: Record<string, ParamValue>; focus?: string;
};
export type DraftProposal = { case: CaseSelection; base_revision: null }
  | { base_revision: number; params: Record<string, ParamValue>; apply: boolean };
export type ChatInput = { turn_id: string; message: string; conversation_id?: string; cases?: CaseSelection[]; draft?: CaseSelection | DraftSnapshot; targets?: RunTarget[] };
export type ExperimentInput = { file_id: string; name: string; media_type: string };
export type RunSelection = CaseSelection & { conversation_id: string; message_id: string;
  algorithm_id: string; algorithm_version: string; input_file_id: string; params: Record<string, ParamValue> };
export type ActionLink = { action_id: string; run_id: string | null };
export type ActionState = ActionLink & { revision: number };
export type PreparedAction = { action_id: string; revision: number; confirmation: string };
export type RunTarget = { run_id: string; receipt?: string };
export type Measurement = {
  run_id: string;
  source: CaseSelection & { file_id: string; algorithm_id: string; algorithm_version: string };
  size: { width: number; height: number };
  region: { x: number; y: number; width: number; height: number };
  input_basis?: "verified" | "receipt_missing" | "input_unavailable";
  metrics: Record<string, { value: number | null; unit: "px" | "ratio" | "gray" | "levels"; denominator?: number }>;
  histograms: Partial<Record<"input" | "output", number[]>>;
};
export type RunComparisonResult = {
  items: [Measurement, Measurement];
  comparison: {
    scope: "output_only" | "binary_mask" | "aligned_gray";
    reason?: "size_mismatch" | "output_semantics" | "input_unverified" | "input_mismatch" | "polarity_mismatch";
    metrics: Measurement["metrics"];
    attribution: { kind: "unverified" | "same_parameters" | "multiple_parameters" }
      | { kind: "single_parameter"; parameter: string; from: ParamValue; to: ParamValue };
  };
};

export type Transcript = Conversation & { messages: Message[] };

export class ChatError extends Error {
  constructor(message: string, readonly conversation?: string, readonly status?: number, readonly action?: ActionState) { super(message); }
}

async function request(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  const res = await fetch("/api/assistant" + path, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const link = typeof body?.action_id === "string" && Number.isInteger(body.revision) ? body as ActionState : undefined;
    throw new ChatError(body?.error?.message ?? "服务暂不可用，请稍后重试。", body?.conversation_id, res.status, link);
  }
  return res;
}

const history = "/conversations";
const conversation = (id: string) => history + "/" + encodeURIComponent(id);

export async function listConversations(signal: AbortSignal): Promise<{ items: Conversation[] }> {
  return (await request(history, { signal })).json();
}

export async function getConversation(id: string, signal: AbortSignal): Promise<Transcript> {
  return (await request(conversation(id), { signal })).json();
}

export async function renameConversation(id: string, title: string, signal: AbortSignal): Promise<Conversation> {
  return (await request(conversation(id), { signal, method: "PATCH", body: JSON.stringify({ title }) })).json();
}

export async function deleteConversation(id: string, signal: AbortSignal) {
  await request(conversation(id), { signal, method: "DELETE" });
}

export async function stopTurn(id: string, signal: AbortSignal): Promise<{ status: Exclude<Message["status"], "streaming"> }> {
  return (await request("/turns/" + encodeURIComponent(id) + "/stop", { signal, method: "POST" })).json();
}

export async function prepareInput(source: File | (CaseSelection & { material_id: string }), signal: AbortSignal): Promise<ExperimentInput> {
  const form = new FormData();
  if (source instanceof File) form.append("file", source);
  return (await request("/experiment-inputs", { method: "POST", signal,
    body: source instanceof File ? form : JSON.stringify(source),
  })).json();
}

const actionPath = (id: string) => "/actions/" + encodeURIComponent(id);
const actionSignal = (signal: AbortSignal) => AbortSignal.any([signal, AbortSignal.timeout(15_000)]);

export async function prepareAction(selection: RunSelection, signal: AbortSignal, previous?: ActionState): Promise<PreparedAction> {
  return (await request("/actions", { signal: actionSignal(signal), method: "POST", body: JSON.stringify({
    ...selection, ...(previous ? { action_id: previous.action_id, expected_revision: previous.revision } : {}),
  }) })).json();
}

export async function confirmAction(action: PreparedAction, signal: AbortSignal): Promise<{ action_id: string; run_id: string; receipt?: string }> {
  return (await request(actionPath(action.action_id) + "/confirm", { signal: actionSignal(signal), method: "POST",
    body: JSON.stringify({ revision: action.revision, confirmation: action.confirmation }),
  })).json();
}

export async function getAction(actionId: string, signal: AbortSignal): Promise<ActionState> {
  return (await request(actionPath(actionId), { signal: actionSignal(signal), cache: "no-store" })).json();
}

export async function measure(conversationId: string, target: RunTarget, signal: AbortSignal): Promise<{ items: Measurement[] }> {
  return (await request("/measurements", { method: "POST", signal: actionSignal(signal),
    body: JSON.stringify({ conversation_id: conversationId, targets: [target] }),
  })).json();
}

export async function compareRuns(conversationId: string, targets: RunTarget[], region: Measurement["region"] | undefined,
                                  signal: AbortSignal): Promise<RunComparisonResult> {
  const result: unknown = await (await request("/measurements", { method: "POST", signal: actionSignal(signal),
    body: JSON.stringify({ conversation_id: conversationId, targets, ...(region ? { region } : {}) }),
  })).json();
  if (!isComparison(result) || result.items.some((item, index) => item.run_id !== targets[index].run_id)) {
    throw new ChatError("未取得所选的 A/B 产物。");
  }
  return result;
}

export const toolLabels = { find_cases: "查找案例", read_course: "读取讲义", list_algorithms: "查询算法", measure_run: "测量结果",
  compare_runs: "对比实验" };
export const toolStatuses = {
  running: "进行中", available: "完成", partial: "仅找到部分依据", no_evidence: "未找到依据",
  material_missing: "课程材料缺失", not_deployed: "算法未部署",
  scope_changed: "案例或权限已变更", service_unavailable: "服务不可用",
};
export type ToolProgress = { id: string; tool: keyof typeof toolLabels; status: keyof typeof toolStatuses };

type TurnEvent =
  | { type: "started"; conversation: string; messageId: string }
  | { type: "delta"; text: string }
  | { type: "citation"; citation: Citation }
  | { type: "measurement"; measurement: Measurement }
  | { type: "comparison"; result: RunComparisonResult }
  | { type: "tool"; progress: ToolProgress }
  | { type: "draft"; proposal: DraftProposal }
  | { type: "completed"; status: "completed" | "stopped"; notices: EvidenceNotice[] };

const identifier = /^[A-Za-z0-9_-]{1,128}$/;
function isComparison(value: unknown): value is RunComparisonResult {
  const result = value as RunComparisonResult | undefined;
  return Array.isArray(result?.items) && result.items.length === 2
    && result.items[0]?.run_id !== result.items[1]?.run_id
    && result.items.every(item => identifier.test(item?.run_id ?? "") && item.region && item.size
      && identifier.test(item.source?.file_id ?? "") && item.metrics && item.histograms)
    && ["output_only", "binary_mask", "aligned_gray"].includes(result.comparison?.scope)
    && !!result.comparison.metrics && !!result.comparison.attribution;
}

function isCitation(value: Citation) {
  return typeof value.case_id === "string" && identifier.test(value.case_id)
    && Number.isSafeInteger(value.version) && value.version > 0
    && typeof value.material_id === "string" && identifier.test(value.material_id)
    && typeof value.locator === "string" && typeof value.title === "string"
    && (value.recommendation === undefined && value.recommendation_reason === undefined
      || (value.recommendation === "primary" || value.recommendation === "support")
        && typeof value.recommendation_reason === "string" && value.recommendation_reason.length > 0)
    && Number.isSafeInteger(value.section) && value.section >= 0;
}

export async function streamTurn(
  input: ChatInput,
  signal: AbortSignal,
  onEvent: (event: TurnEvent) => void,
) {
  const response = await request("/chat", {
    signal, method: "POST", body: JSON.stringify(input), headers: { Accept: "text/event-stream" },
  });
  if (!response.headers.get("Content-Type")?.startsWith("text/event-stream") || !response.body) {
    throw new ChatError("未收到对话流，请从历史确认发送结果。");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  let conversation: string | undefined;
  let messageId: string | undefined;
  let sequence = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done || signal.aborted) break;
      pending += decoder.decode(value, { stream: true });
      pending = pending.replace(/\r\n/g, "\n");
      let end: number;
      while ((end = pending.indexOf("\n\n")) !== -1) {
        const lines = pending.slice(0, end).split("\n");
        pending = pending.slice(end + 2);
        const event = lines.find(line => line.startsWith("event:"))?.slice(6).trim();
        const data = lines.filter(line => line.startsWith("data:")).map(line => line.slice(5).trimStart()).join("\n");
        if (!data) continue;
        const payload = JSON.parse(data);
        if (!payload || payload.turn_id !== input.turn_id || !Number.isSafeInteger(payload.seq)
            || payload.seq <= sequence || typeof payload.conversation_id !== "string" || !payload.conversation_id
            || typeof payload.message_id !== "string" || !payload.message_id) continue;
        if (event === "turn.started" && !conversation) {
          if (input.conversation_id && input.conversation_id !== payload.conversation_id) continue;
          conversation = payload.conversation_id;
          messageId = payload.message_id;
          sequence = payload.seq;
          onEvent({ type: "started", conversation: payload.conversation_id, messageId: payload.message_id });
          continue;
        }
        if (!conversation || payload.conversation_id !== conversation || payload.message_id !== messageId) continue;
        sequence = payload.seq;
        if (event === "message.delta" && typeof payload.text === "string") {
          onEvent({ type: "delta", text: payload.text });
        } else if (event === "citation" && isCitation(payload)) {
          onEvent({ type: "citation", citation: payload });
        } else if (event === "artifact.created" && payload.kind === "run_measurement"
                   && identifier.test(payload.measurement?.run_id ?? "") && payload.measurement?.region
                   && payload.measurement?.source && payload.measurement?.metrics && payload.measurement?.histograms) {
          onEvent({ type: "measurement", measurement: payload.measurement });
        } else if (event === "artifact.created" && payload.kind === "run_comparison") {
          const comparison: unknown = payload.comparison;
          if (isComparison(comparison) &&
              (input.targets?.length !== 2 || comparison.items.every((item, i) => item.run_id === input.targets![i].run_id))) {
            onEvent({ type: "comparison", result: comparison });
          }
        } else if (event === "action.required" && payload.kind === "experiment_draft") {
          const { base_revision, case: selection, params, apply } = payload;
          if (base_revision === null && typeof selection?.case_id === "string" && identifier.test(selection.case_id)
              && Number.isSafeInteger(selection.version) && selection.version > 0) {
            onEvent({ type: "draft", proposal: { base_revision, case: selection } });
          } else if (Number.isSafeInteger(base_revision) && base_revision > 0 && typeof apply === "boolean"
              && params && typeof params === "object" && !Array.isArray(params) && Object.entries(params).every(([key, value]) =>
                identifier.test(key) && (typeof value === "string" || typeof value === "boolean" || Number.isFinite(value)))) {
            onEvent({ type: "draft", proposal: { base_revision, params, apply } });
          }
        } else if (event === "tool.started" || event === "tool.completed" || event === "tool.failed") {
          const id = payload.call_id;
          const tool = payload.tool;
          const status = event === "tool.started" ? "running" : event === "tool.completed" ? payload.status : payload.code;
          if (typeof id === "string" && identifier.test(id) && typeof tool === "string" && typeof status === "string"
              && Object.prototype.hasOwnProperty.call(toolLabels, tool)
              && Object.prototype.hasOwnProperty.call(toolStatuses, status)) {
            onEvent({ type: "tool", progress: { id, tool: tool as ToolProgress["tool"], status: status as ToolProgress["status"] } });
          }
        } else if (event === "turn.failed") {
          throw new ChatError(payload.message || "回答未完成。", conversation);
        } else if (event === "turn.completed" && (payload.status === "completed" || payload.status === "stopped")) {
          onEvent({ type: "completed", status: payload.status,
            notices: Array.isArray(payload.case_evidence) ? payload.case_evidence : [] });
          return;
        }
      }
    }
    throw new ChatError("连接已中断，可重新打开会话查看已保存的回答。", conversation);
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
