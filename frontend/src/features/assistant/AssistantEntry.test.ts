// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";
import { currentActor, setToken, signOut } from "../platform";
import AssistantEntry from "./AssistantEntry.vue";

const actor = (id: string) => ({ user_id: id, display_name: id, role_id: "student", permissions: [], classes: [] });
const historyPath = "/api/assistant/conversations";
const meta = { conversation_id: "c01", title: "为什么只保留一条边？", updated_at: "2027-01-01T00:00:00Z" };
const answer = "弱边必须连到强边才会保留。";
const base = { conversation_id: "c01", message_id: "m02" };
const event = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const saved = {
  ...meta,
  messages: [
    { message_id: "m01", seq: 1, role: "user", content: meta.title, status: "completed" },
    { ...base, seq: 2, role: "assistant", content: answer, status: "completed" },
  ],
};

afterEach(() => { signOut(); vi.unstubAllGlobals(); });

async function open(fetcher: (url: string, init?: RequestInit) => Promise<Response>) {
  vi.stubGlobal("fetch", fetcher);
  currentActor.value = actor("alice");
  setToken("alice-token");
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

test("问第一问后进入对应历史，重新打开还能读到答复", async () => {
  let received = false;
  const { wrapper, router } = await open(async (url, init) => {
    if (url === historyPath) return Response.json({ items: received ? [meta] : [] });
    if (url === historyPath + "/c01") return Response.json(saved);
    expect(url).toBe("/api/assistant/chat");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer alice-token");
    const { turn_id, message, ...rest } = JSON.parse(String(init?.body));
    expect(turn_id).toMatch(/^[a-f0-9-]{36}$/i);
    expect(message).toBe(meta.title);
    expect(rest).toEqual({});
    received = true;
    return new Response(
      event("turn.started", { ...base, turn_id, seq: 1 })
      + event("message.delta", { ...base, turn_id, seq: 2, text: answer })
      + event("turn.completed", { ...base, turn_id, seq: 3, status: "completed" }),
      { headers: { "Content-Type": "text/event-stream" } },
    );
  });
  expect(received).toBe(false);
  expect(wrapper.text()).toContain("暂无会话");
  await wrapper.get('textarea[aria-label="问题"]').setValue(meta.title);
  await wrapper.get("form").trigger("submit");
  await flushPromises();
  expect(router.currentRoute.value.query.chat).toBe("c01");
  expect(wrapper.text()).toContain(answer);
  await wrapper.get('a[href="/assistant?chat=new"]').trigger("click");
  await flushPromises();
  expect(wrapper.text()).not.toContain(answer);
  await wrapper.get('a[href="/assistant?chat=c01"]').trigger("click");
  await flushPromises();
  expect(wrapper.text()).toContain(answer);
  wrapper.unmount();
});

test("会话可改名；取消删除保留对话，确认后回到空白", async () => {
  let conversation = saved;
  let deleted = false;
  const { wrapper, router } = await open(async (url, init) => {
    if (url === historyPath) return Response.json({ items: deleted ? [] : [conversation] });
    expect(url).toBe(historyPath + "/c01");
    if (init?.method === "PATCH") {
      conversation = { ...conversation, title: JSON.parse(String(init.body)).title };
      return Response.json(conversation);
    }
    if (init?.method === "DELETE") {
      deleted = true;
      return new Response(null, { status: 204 });
    }
    return Response.json(conversation);
  });
  await wrapper.get('a[href="/assistant?chat=c01"]').trigger("click");
  await flushPromises();
  const button = (label: string) => wrapper.findAll("button").find(item => item.text() === label)!;
  await button("改名").trigger("click");
  await wrapper.get('input[aria-label="会话标题"]').setValue("双阈值复习");
  await wrapper.get('form[aria-label="会话改名"]').trigger("submit");
  await flushPromises();
  expect(wrapper.get("h1").text()).toBe("双阈值复习");
  await button("删除").trigger("click");
  await button("取消").trigger("click");
  expect(deleted).toBe(false);
  await button("删除").trigger("click");
  await button("确认删除").trigger("click");
  await flushPromises();
  expect(router.currentRoute.value.query.chat).toBe("new");
  expect(wrapper.text()).toContain("暂无会话");
  expect(wrapper.text()).not.toContain(answer);
  wrapper.unmount();
});

test("模型未启用时保留原问题供重试", async () => {
  const { wrapper, router } = await open(async url => url === historyPath
    ? Response.json({ items: [] })
    : Response.json({ error: { message: "聊天模型尚未启用。可保留问题，稍后重试。" } }, { status: 503 }));
  const input = wrapper.get<HTMLTextAreaElement>('textarea[aria-label="问题"]');
  await input.setValue(meta.title);
  await wrapper.get("form").trigger("submit");
  await flushPromises();
  expect(input.element.value).toBe(meta.title);
  expect(wrapper.get('[role="alert"]').text()).toContain("聊天模型尚未启用");
  expect(router.currentRoute.value.query.chat).toBe("new");
  wrapper.unmount();
});

test("退出立即清空，旧账号迟到的答复不能接管新账号的会话", async () => {
  let late!: () => void;
  const { wrapper, router } = await open(async (url, init) => {
    const auth = new Headers(init?.headers).get("Authorization");
    if (url === historyPath) return Response.json({ items: auth === "Bearer alice-token" ? [meta] : [] });
    expect(url).toBe("/api/assistant/chat");
    expect(auth).toBe("Bearer alice-token");
    const { turn_id } = JSON.parse(String(init?.body));
    return new Promise<Response>(resolve => {
      late = () => resolve(new Response(
        event("turn.started", { ...base, turn_id, seq: 1 })
        + event("turn.completed", { ...base, turn_id, seq: 2, status: "completed" }),
        { headers: { "Content-Type": "text/event-stream" } },
      ));
    });
  });
  expect(wrapper.text()).toContain(meta.title);
  await wrapper.get('textarea[aria-label="问题"]').setValue("旧账号的私有草稿？");
  await wrapper.get("form").trigger("submit");
  signOut();
  await flushPromises();
  expect(wrapper.text()).not.toContain(meta.title);
  expect(wrapper.find("textarea").exists()).toBe(false);
  setToken("bob-token");
  currentActor.value = actor("bob");
  await flushPromises();
  late();
  await flushPromises();
  expect(router.currentRoute.value.query.chat).toBe("new");
  expect(wrapper.text()).toContain("暂无会话");
  expect(wrapper.get<HTMLTextAreaElement>("textarea").element.value).toBe("");
  expect(wrapper.text()).not.toContain(meta.title);
  wrapper.unmount();
});
