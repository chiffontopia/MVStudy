// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";
import { currentActor, setToken, signOut } from "../platform";
import AssistantEntry from "./AssistantEntry.vue";

const edge = { case_id: "cv-09-edge", version: 1, title: "双阈值边缘分档" };
const canny = { case_id: "cv-11-canny", version: 1, title: "Canny 边缘追踪" };
const current = { ...edge, version: 2 };
const path = "/api/assistant/conversations";
const conversation = { conversation_id: "c01", title: "对比双阈值", updated_at: "" };

afterEach(() => { signOut(); vi.unstubAllGlobals(); });

test("案例预选不发问、移除后可换成双案；只把当轮核验的资料位置变成链接", async () => {
  const sent: Record<string, unknown>[] = [];
  const messages: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/cases") return Response.json({ items: [current, canny] });
    if (url === "/api/cases/cv-09-edge/versions/1") return Response.json(edge);
    if (url === path) return Response.json({ items: sent.length ? [conversation] : [] });
    if (url === path + "/c01") return Response.json({ ...conversation, messages });
    expect(url).toBe("/api/assistant/chat");
    const body = JSON.parse(String(init?.body));
    sent.push(body);
    const base = { conversation_id: "c01", message_id: "a" + sent.length, turn_id: body.turn_id };
    const event = (name: string, seq: number, data = {}) => "event: " + name + "\ndata: "
      + JSON.stringify({ ...base, seq, ...data }) + "\n\n";
    const text = "[伪造依据](https://invalid.example/source)";
    messages.push(
      { ...base, message_id: "u" + sent.length, role: "user", content: body.message, status: "completed",
        referenced_cases: sent.length === 1 ? [current, canny] : [] },
      { ...base, role: "assistant", content: text, status: "completed" },
    );
    return new Response(event("turn.started", 1)
      + event("citation", 2, sent.length === 1
        ? { ...current, material_id: "lesson-2", locator: "三档", section: 2 }
        : { ...canny, material_id: "lesson-11", locator: "弱边追踪", section: 2,
            recommendation: "primary", recommendation_reason: "比较相连与孤立弱边。" })
      + event("message.delta", 3, { text })
      + event("turn.completed", 4, { status: "completed" }), { headers: { "Content-Type": "text/event-stream" } });
  }));
  currentActor.value = { user_id: "alice", display_name: "Alice", role_id: "student", permissions: ["case.read"], classes: [] };
  setToken("fixture-token");
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: "/assistant", component: AssistantEntry },
    { path: "/login", component: { template: "<div/>" } },
    { path: "/cases/:caseId/versions/:version", name: "case-detail", component: { template: "<div/>" } },
  ] });
  await router.push("/assistant?chat=new&case_id=cv-09-edge&version=1");
  const wrapper = mount(RouterView, { global: { plugins: [router] } });
  await vi.dynamicImportSettled();
  await flushPromises();
  expect(sent).toHaveLength(0);
  expect(wrapper.get<HTMLTextAreaElement>("textarea").element.value).toBe("");
  await wrapper.get('button[aria-label="移除 双阈值边缘分档 v1"]').trigger("click");
  const select = wrapper.get('select[aria-label="引用案例"]');
  await select.setValue(edge.case_id);
  await select.setValue(canny.case_id);
  await wrapper.get("textarea").setValue(conversation.title);
  await wrapper.get("form").trigger("submit");
  await flushPromises();
  expect(sent[0].cases).toEqual([
    { case_id: current.case_id, version: 2 }, { case_id: canny.case_id, version: 1 },
  ]);
  expect(wrapper.get('a[href="/cases/cv-09-edge/versions/2#sec-lesson-2-2"]').text()).toContain("三档");
  expect(wrapper.find('a[href*="invalid.example"]').exists()).toBe(false);
  expect(wrapper.find('button[aria-label^="移除"]').exists()).toBe(false);

  await wrapper.get("textarea").setValue("同样暗的两条边为什么只留一条？");
  await wrapper.get("form").trigger("submit");
  await flushPromises();
  expect(sent[1].cases).toBeUndefined();
  expect(sent[1].conversation_id).toBe("c01");
  const recommendation = wrapper.get('a[href="/cases/cv-11-canny/versions/1#sec-lesson-11-2"]');
  expect(recommendation.text()).toContain("主案例");
  expect(recommendation.text()).toContain("比较相连与孤立弱边。");
  await router.push("/assistant?chat=new");
  await router.push("/assistant?chat=c01");
  await flushPromises();
  expect(wrapper.find('a[href*="#sec-"]').exists()).toBe(false);
  expect(wrapper.text()).toContain("当前资料");
  wrapper.unmount();
});
