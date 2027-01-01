// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";
import { currentActor, setToken, signOut } from "../platform";
import AssistantEntry from "./AssistantEntry.vue";

const historyPath = "/api/assistant/conversations";
const meta = { conversation_id: "c01", title: "为什么保留弱边？", updated_at: "2027-01-01T00:00:00Z" };
const base = { conversation_id: "c01", message_id: "assistant-1" };
const first = "弱边要连接强边。\n\n";
const rest = [
  "- **双阈值**",
  "- 参考公式 $x^2$",
  "",
  "$$",
  "\\sum_{i=1}^n x_i",
  "$$",
  "",
  "```html",
  '<img src="https://invalid.example/inside-code">',
  "```",
  "",
  '<img src="https://invalid.example/outside-code">',
  "![外部图](https://invalid.example/no-fetch) [危险](javascript:alert%281%29)",
].join("\n");

async function open(fetcher: (url: string, init?: RequestInit) => Promise<Response>) {
  vi.stubGlobal("fetch", fetcher);
  setToken("fixture-token");
  currentActor.value = { user_id: "alice", display_name: "alice", role_id: "student", permissions: [], classes: [] };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/assistant", component: AssistantEntry }, { path: "/login", component: { template: "<div/>" } }],
  });
  await router.push("/assistant?chat=new");
  const wrapper = mount(RouterView, { global: { plugins: [router] } });
  await vi.dynamicImportSettled();
  await flushPromises();
  return { wrapper, router };
}

afterEach(() => { signOut(); vi.unstubAllGlobals(); });

test("跨 UTF-8/事件边界立即阅读，重复序号不追加，并以安全格式找回同一正文", async () => {
  const encoder = new TextEncoder();
  let writer!: ReadableStreamDefaultController<Uint8Array>;
  let turn = "";
  let saved = "";
  const event = (name: string, seq: number, detail = {}) =>
    `event: ${name}\r\ndata: ${JSON.stringify({ ...base, seq, turn_id: turn, ...detail })}\r\n\r\n`;
  const { wrapper, router } = await open(async (url, init) => {
    if (url === historyPath) return Response.json({ items: saved ? [meta] : [] });
    if (url === historyPath + "/c01") return Response.json({
      ...meta,
      messages: [{ ...base, turn_id: turn, role: "assistant", status: "completed", content: saved }],
    });
    expect(url).toBe("/api/assistant/chat");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer fixture-token");
    turn = JSON.parse(String(init?.body)).turn_id;
    return new Response(new ReadableStream({ start(controller) { writer = controller; } }), {
      headers: { "Content-Type": "text/event-stream" },
    });
  });
  const push = (input: string) => writer.enqueue(encoder.encode(input));
  const input = wrapper.get<HTMLTextAreaElement>("textarea");
  await input.setValue(meta.title);
  await input.trigger("keydown", { key: "Enter", shiftKey: true });
  expect(turn).toBe("");
  await input.trigger("keydown", { key: "Enter", isComposing: true });
  expect(turn).toBe("");
  await input.trigger("keydown", { key: "Enter" });
  await flushPromises();

  const started = encoder.encode(event("turn.started", 1));
  writer.enqueue(started.slice(0, -3));
  writer.enqueue(started.slice(-3));
  const delta = encoder.encode(event("message.delta", 2, { text: first }));
  const utf8 = delta.findIndex(byte => byte >= 0xe0);
  writer.enqueue(delta.slice(0, utf8 + 1));
  await flushPromises();
  expect(wrapper.text()).not.toContain(first.trim());
  writer.enqueue(delta.slice(utf8 + 1));
  await flushPromises();
  expect(wrapper.text()).toContain(first.trim());
  expect(wrapper.text()).toContain("正在生成");
  expect(router.currentRoute.value.query.chat).toBe("c01");
  const finished = event("message.delta", 2, { text: "重复片段" })
    + event("message.delta", 3, { text: rest, message_id: "wrong-message" })
    + event("message.delta", 3, { text: rest });
  push(finished);
  await flushPromises();
  expect(wrapper.findAll("article.assistant")).toHaveLength(1);
  expect(wrapper.text()).not.toContain("重复片段");
  expect(wrapper.findAll("li")).toHaveLength(2);
  expect(wrapper.get("strong").text()).toBe("双阈值");
  expect(wrapper.findAll("math")).toHaveLength(2);
  expect(wrapper.get("pre code").text()).toContain("<img");
  expect(wrapper.find("img, a[href*=javascript], a[href*=invalid]").exists()).toBe(false);

  saved = first + rest;
  push(event("turn.completed", 4, { status: "completed" }));
  writer.close();
  await flushPromises();
  expect(router.currentRoute.value.query.chat).toBe("c01");
  expect(wrapper.findAll("article.assistant")).toHaveLength(1);
  expect(wrapper.findAll("li")).toHaveLength(2);
  expect(wrapper.text()).not.toContain("正在生成");
  wrapper.unmount();
});

test("实际工具状态先于正文，更新同一调用并忽略未知工具和其他消息的事件", async () => {
  const encoder = new TextEncoder();
  let writer!: ReadableStreamDefaultController<Uint8Array>;
  let turn = "";
  const push = (name: string, seq: number, detail = {}) => writer.enqueue(encoder.encode(
    `event: ${name}\ndata: ${JSON.stringify({ ...base, seq, turn_id: turn, ...detail })}\n\n`,
  ));
  const { wrapper } = await open(async (url, init) => {
    if (url === historyPath) return Response.json({ items: [] });
    if (url === historyPath + "/c01") return Response.json({
      ...meta, messages: [{ ...base, turn_id: turn, role: "assistant", status: "completed", content: "核对结果。" }],
    });
    turn = JSON.parse(String(init?.body)).turn_id;
    return new Response(new ReadableStream({ start(controller) { writer = controller; } }), {
      headers: { "Content-Type": "text/event-stream" },
    });
  });
  await wrapper.get("textarea").setValue("哪里能运行？");
  await wrapper.get("textarea").trigger("keydown", { key: "Enter" });
  await flushPromises();
  push("turn.started", 1);
  push("tool.started", 2, { tool: "list_algorithms", call_id: "tool_1" });
  await flushPromises();
  const tools = () => wrapper.get('[aria-label="查证进度"]');
  expect(tools().text()).toContain("查询算法 · 进行中");
  expect(wrapper.text()).not.toContain("核对结果");
  push("tool.completed", 3, { tool: "list_algorithms", call_id: "tool_1", status: "available", message_id: "other" });
  push("tool.started", 3, { tool: "run_script", call_id: "tool_2" });
  push("tool.failed", 4, { tool: "list_algorithms", call_id: "tool_1", code: "service_unavailable", message: "private fixture" });
  push("message.delta", 5, { text: "核对结果。" });
  await flushPromises();
  expect(tools().text()).toBe("查询算法 · 服务不可用");
  expect(wrapper.text()).toContain("核对结果。");
  expect(wrapper.text()).not.toMatch(/private fixture|run_script|进行中/);
  push("turn.completed", 6, { status: "completed" });
  writer.close();
  await flushPromises();
  wrapper.unmount();
});
