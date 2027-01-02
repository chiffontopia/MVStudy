// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";
import { currentActor, setToken, signOut } from "../platform";
import AssistantEntry from "./AssistantEntry.vue";

const history = "/api/assistant/conversations";
const canny = { case_id: "cv-11-canny", version: 1 };
const meta = { conversation_id: "draft-chat", title: "准备实验", updated_at: "2027-01-01T00:00:00Z" };
const rule = { type: "integer", minimum: 0, maximum: 255 };

afterEach(() => { signOut(); vi.unstubAllGlobals(); });

test("案例与口头操作共享一张方案；手调不发送，迟到建议不覆盖手调", async () => {
  setToken("fixture-token");
  currentActor.value = { user_id: "alice", display_name: "alice", role_id: "student", permissions: ["case.read", "run.create"], classes: [] };
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/assistant", component: AssistantEntry }] });
  await router.push("/assistant?chat=new");
  const messages: object[] = [];
  const posts: { draft?: { revision: number; params: Record<string, number> }; cases?: unknown[] }[] = [];
  const encoder = new TextEncoder();
  let later!: () => void;
  let multiple = false;
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === history) return Response.json({ items: [] });
    if (url === history + "/draft-chat") return Response.json({ ...meta, messages });
    if (url.startsWith("/api/cases")) return Response.json({ ...canny, title: "Canny 边缘检测", materials: [], items: [] });
    if (url.startsWith("/api/algorithms?")) return Response.json({ items: [{ algorithm_id: "canny", algorithm_version: "1",
      name: "Canny 边缘检测",
      param_constraints: [{ kind: "gt", field: "high", other: "low", message: "高阈值须高于 A1 的下限。" }],
      input_schema: { properties: { params: { properties: {
        low: { ...rule, description: "低阈值", default: 50 }, high: { ...rule, description: "高阈值", default: 150 },
      } } } } }, ...(multiple ? [{ algorithm_id: "sobel", algorithm_version: "1", name: "Sobel 边缘检测",
        input_schema: { properties: { params: { properties: { threshold: { ...rule, description: "梯度幅值阈值", default: 80 } } } } },
      }] : [])] });
    expect(url).toBe("/api/assistant/chat");
    const input = JSON.parse(String(init?.body));
    const n = posts.push(input);
    const { turn_id } = input;
    const message_id = "assistant-" + n;
    messages.push({ message_id, turn_id, role: "assistant", status: "completed", content: n === 4 ? "" : "实验建议" });
    const frame = (seq: number, name: string, body = {}) => encoder.encode(`event: ${name}\ndata: ${JSON.stringify({
      conversation_id: meta.conversation_id, turn_id, message_id, seq, ...body,
    })}\n\n`);
    return new Response(new ReadableStream({ start(writer) {
      writer.enqueue(frame(1, "turn.started"));
      const done = () => {
        if (n !== 4) writer.enqueue(frame(2, "action.required", n !== 2 ? { kind: "experiment_draft", base_revision: null, case: canny }
          : { kind: "experiment_draft", base_revision: input.draft.revision, params: { high: 80 }, apply: true }));
        writer.enqueue(frame(3, "turn.completed", { status: "completed" }));
        writer.close();
      };
      if (n === 2) later = done; else done();
    } }), { headers: { "Content-Type": "text/event-stream" } });
  });
  vi.stubGlobal("fetch", fetcher);
  const wrapper = mount(RouterView, { global: { plugins: [router] } });
  await vi.dynamicImportSettled();
  await flushPromises();
  await wrapper.get("textarea").setValue("准备 Canny 实验");
  await wrapper.get("form.chat-compose").trigger("submit");
  await flushPromises();
  const high = wrapper.get<HTMLInputElement>('input[aria-label="高阈值"]');
  expect(high.element.value).toBe("150");
  expect(wrapper.get('[aria-label="实验方案"]').text()).toContain("150");
  await high.setValue("50");
  expect(wrapper.text()).toContain("高阈值须高于 A1 的下限。");
  await high.setValue("120");
  expect(wrapper.text()).not.toContain("高阈值须高于 A1 的下限。");
  expect(wrapper.get('[aria-label="实验方案"]').text()).toContain("120");
  expect(posts).toHaveLength(1);
  await wrapper.get("textarea").setValue("把高阈值改为 80");
  await wrapper.get("form.chat-compose").trigger("submit");
  await flushPromises();
  expect(posts[1].draft?.params.high).toBe(120);
  await high.setValue("110");
  later();
  await flushPromises();
  expect(high.element.value).toBe("110");
  expect(wrapper.get('[aria-label="实验方案"]').text()).toContain("110");
  multiple = true;
  await wrapper.get("textarea").setValue("再准备一份 Canny 实验");
  await wrapper.get("form.chat-compose").trigger("submit");
  await flushPromises();
  const algorithm = wrapper.get<HTMLSelectElement>('select[data-field="algorithm"]');
  expect(algorithm.element.value).toBe("");
  expect(algorithm.findAll("option").map(option => option.text())).toEqual(["选择算法", "Canny 边缘检测", "Sobel 边缘检测"]);
  expect(wrapper.findAll('[aria-label="实验方案"]')).toHaveLength(2);
  await algorithm.setValue("sobel:1");
  const latest = wrapper.findAll('[aria-label="实验方案"]')[1];
  expect(latest.text()).toContain("Sobel 边缘检测");
  expect(latest.text()).toContain("80");
  currentActor.value!.permissions = ["case.read"];
  await flushPromises();
  expect(wrapper.find('input[type="file"]').exists()).toBe(false);
  expect(latest.text()).toContain("没有实验运行权限");
  expect(posts).toHaveLength(3);
  expect(posts[2].draft).toBeUndefined();
  await wrapper.get("textarea").setValue("准备形态学实验");
  await wrapper.get("form.chat-compose").trigger("submit");
  await flushPromises();
  expect(posts[3].draft).toBeUndefined();
  expect(posts[3].cases).toBeUndefined();
  expect(wrapper.findAll<HTMLElement>("article.assistant")[3].element.style.display).toBe("none");
  expect(fetcher.mock.calls.filter(([url]) => url.startsWith("/api/runs"))).toHaveLength(0);
  wrapper.unmount();
});
