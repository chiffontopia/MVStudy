import { getToken } from "../platform";

export type Conversation = {
  conversation_id: string;
  title: string;
  updated_at: string;
};

type Message = {
  message_id: string;
  role: "user" | "assistant";
  content: string;
  status: "streaming" | "completed" | "stopped" | "failed";
};

export type Transcript = Conversation & { messages: Message[] };

export class ChatError extends Error {
  constructor(message: string, readonly conversation?: string) { super(message); }
}

async function request(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  if (init.body) headers.set("Content-Type", "application/json");
  const res = await fetch("/api/assistant" + path, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ChatError(body?.error?.message ?? "服务暂不可用，请稍后重试。", body?.conversation_id);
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

export async function streamTurn(
  input: { turn_id: string; message: string; conversation_id?: string },
  signal: AbortSignal,
  onStarted: (id: string) => void,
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
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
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
        if (payload.turn_id !== input.turn_id) continue;
        const id: unknown = payload.conversation_id;
        if (event === "turn.started" && !conversation && typeof id === "string" && id) {
          conversation = id;
          onStarted(id);
        }
        if (!conversation || id !== conversation) continue;
        if (event === "turn.failed") throw new ChatError(payload.message, conversation);
        if (event === "turn.completed") return;
      }
    }
    throw new ChatError("连接已中断，请从历史确认发送结果。");
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
