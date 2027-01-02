// @vitest-environment jsdom
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter, RouterView } from "vue-router";
import { currentActor, setToken, signOut } from "../platform";
import AssistantEntry from "./AssistantEntry.vue";

const history = "/api/assistant/conversations";
const actions = "/api/assistant/actions";
const canny = { case_id: "cv-11-canny", version: 1 };
const meta = { conversation_id: "run-chat", title: "准备实验", updated_at: "2027-01-01T00:00:00Z" };
const algorithm = { algorithm_id: "canny", algorithm_version: "1", name: "Canny 边缘检测",
  input_schema: { properties: { params: { properties: {
    low: { type: "integer", default: 50, description: "低阈值" },
    high: { type: "integer", default: 150, description: "高阈值" },
  } } } } };
const run = { run_id: "run-original", status: "failed", outputs: [], elapsed_ms: null,
  error: { code: "worker_lost", message: "运行进程中断，请重新提交。" } };

afterEach(() => { signOut(); vi.unstubAllGlobals(); });

async function entry(chat: string) {
  setToken("fixture-token");
  currentActor.value = { user_id: "alice", display_name: "Alice", role_id: "student", permissions: ["case.read", "run.create"], classes: [] };
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/assistant", component: AssistantEntry }] });
  await router.push(`/assistant?chat=${chat}`);
  const wrapper = mount(RouterView, { attachTo: document.body, global: { plugins: [router] } });
  await vi.dynamicImportSettled();
  await flushPromises();
  return { wrapper, router };
}

test("核对当前选择后才能确认；丢包只核对原动作，再次尝试使用原凭据", async () => {
  const messages: object[] = [];
  const requests: object[] = [];
  let committed = false;
  let lost = true;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === history) return Response.json({ items: [meta] });
    if (url === `${history}/run-chat`) return Response.json({ ...meta, messages });
    if (url.startsWith("/api/cases")) return Response.json({ ...canny, title: algorithm.name, items: [], materials: [] });
    if (url.startsWith("/api/algorithms?")) return Response.json({ items: [algorithm] });
    if (url === "/api/assistant/experiment-inputs") return Response.json({ file_id: "source-1", name: "choice.png", media_type: "image/png" });
    if (url === actions) {
      requests.push(JSON.parse(String(init?.body)));
      return Response.json({ action_id: "action-original", revision: 1, confirmation: "original-credential" }, { status: 201 });
    }
    if (url === `${actions}/action-original/confirm`) {
      requests.push(JSON.parse(String(init?.body)));
      if (lost) { lost = false; throw new TypeError("transport lost"); }
      committed = true;
      return Response.json({ action_id: "action-original", run_id: run.run_id, status: "queued", receipt: "run-receipt" }, { status: 202 });
    }
    if (url === `${actions}/action-original`) return Response.json({ action_id: "action-original", revision: 1, run_id: committed ? run.run_id : null });
    if (url === `/api/runs/${run.run_id}`) return Response.json(run);
    expect(url).toBe("/api/assistant/chat");
    const { turn_id } = JSON.parse(String(init?.body));
    const message_id = "run-message";
    messages.push({ message_id, turn_id, role: "assistant", status: "completed", content: "" });
    const frames = [
      ["turn.started", {}], ["action.required", { kind: "experiment_draft", base_revision: null, case: canny }],
      ["turn.completed", { status: "completed" }],
    ];
    return new Response(frames.map(([name, body], ix) => `event: ${name}\ndata: ${JSON.stringify({
      conversation_id: meta.conversation_id, turn_id, message_id, seq: ix + 1, ...(body as object),
    })}\n\n`).join(""), { headers: { "Content-Type": "text/event-stream" } });
  }));
  const { wrapper } = await entry("new");
  const click = (label: string) => wrapper.findAll("button").find(button => button.text() === label)!.trigger("click");
  try {
    await wrapper.get("textarea").setValue("准备 Canny 实验");
    await wrapper.get("form.chat-compose").trigger("submit");
    await flushPromises();
    const file = wrapper.get<HTMLInputElement>('input[type="file"]');
    Object.defineProperty(file.element, "files", { value: [new File(["fixture"], "choice.png", { type: "image/png" })] });
    await file.trigger("change");
    await flushPromises();
    await wrapper.get('input[data-field="high"]').setValue("80");
    expect(requests).toEqual([]);
    await click("核对并运行");
    expect(wrapper.get('dialog[aria-labelledby="run-confirm-title"]').text()).toMatch(/choice\.png.*低阈值50.*高阈值80/s);
    expect(requests).toEqual([]);
    await click("确认运行");
    await flushPromises();
    expect(requests).toEqual([{ ...canny, conversation_id: "run-chat", message_id: "run-message",
      algorithm_id: "canny", algorithm_version: "1", input_file_id: "source-1", params: { low: 50, high: 80 },
    }, { revision: 1, confirmation: "original-credential" }]);
    expect(wrapper.text()).toContain("等待确认结果");
    await click("再次确认原方案");
    await flushPromises();
    expect(requests).toHaveLength(3);
    expect(requests[2]).toEqual(requests[1]);
    expect(wrapper.text()).toContain(run.error.message);
    expect(wrapper.text()).toContain(run.run_id);
    expect(wrapper.find('[aria-label="实验方案"]').exists()).toBe(false);
  } finally { wrapper.unmount(); }
});

test("刷新后从空正文消息仅按原编号重查 A3，迟到结果不会落入另一会话", async () => {
  let finish!: (value: Response) => void;
  const fetcher = vi.fn(async (url: string) => {
    if (url === history) return Response.json({ items: [meta] });
    if (url === `${history}/run-chat`) return Response.json({ ...meta, messages: [
      { message_id: "run-message", turn_id: "turn", role: "assistant", status: "completed", content: "", run_id: run.run_id, action_id: "action-original" },
    ] });
    if (url === `${history}/other`) return Response.json({ ...meta, conversation_id: "other", messages: [] });
    if (url === `/api/runs/${run.run_id}`) return new Promise<Response>(done => { finish = done; });
    return Response.json({ items: [] });
  });
  vi.stubGlobal("fetch", fetcher);
  const { wrapper, router } = await entry("run-chat");
  try {
    expect(wrapper.get('section[aria-label="实验运行"]').isVisible()).toBe(true);
    expect(wrapper.text()).toContain(run.run_id);
    await router.push("/assistant?chat=other");
    finish(Response.json(run));
    await flushPromises();
    expect(wrapper.text()).not.toContain(run.run_id);
    expect(fetcher.mock.calls.map(([url]) => url).filter(url => url.startsWith(actions))).toEqual([]);
  } finally { wrapper.unmount(); }
});

test("成功卡片先本地显示真实测量，再用具体运行追问", async () => {
  const urlStub = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:test");
  const requests: { url: string; body?: Record<string, unknown> }[] = [];
  let reply: object | undefined;
  const data = {
    run_id: run.run_id, source: { ...canny, file_id: "png-1", algorithm_id: "canny", algorithm_version: "1" },
    size: { width: 384, height: 240 }, region: { x: 0, y: 0, width: 384, height: 240 },
    metrics: { edge_pixels: { value: 559, unit: "px" }, edge_density: { value: 559 / 92160, unit: "ratio", denominator: 92160 } },
    histograms: {}, input_basis: "receipt_missing",
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({ url, body });
    if (url === history) return Response.json({ items: [meta] });
    if (url === history + "/run-chat") return Response.json({ ...meta, messages: [
      { message_id: "run-message", turn_id: "draft", role: "assistant", status: "completed",
        content: "", run_id: run.run_id, action_id: "action-original" },
      ...(reply ? [reply] : []),
    ] });
    if (url === "/api/runs/" + run.run_id) return Response.json({ ...run, status: "succeeded", error: null,
      outputs: [{ file_id: "png-1", label: algorithm.name }] });
    if (url.endsWith("/outputs/png-1")) return new Response("fixture", { headers: { "Content-Type": "image/png" } });
    if (url === "/api/assistant/measurements") return Response.json({ items: [data] });
    if (url === "/api/assistant/chat") {
      reply = { message_id: "explanation", turn_id: body!.turn_id, role: "assistant", status: "completed", content: "所选区域没有白边缘。" };
      const frames = [
        ["turn.started", {}],
        ["artifact.created", { kind: "run_measurement", measurement: { ...data, region: { x: 192, y: 0, width: 192, height: 240 },
          metrics: { edge_pixels: { value: 0, unit: "px" } } } }],
        ["message.delta", { text: "所选区域没有白边缘。" }],
        ["turn.completed", { status: "completed" }],
      ];
      return new Response(frames.map(([name, values], i) => `event: ${name}\ndata: ${JSON.stringify({
        conversation_id: meta.conversation_id, turn_id: body!.turn_id, message_id: "explanation", seq: i + 1, ...(values as object),
      })}\n\n`).join(""), { headers: { "Content-Type": "text/event-stream" } });
    }
    return Response.json({ items: [] });
  }));
  const { wrapper } = await entry("run-chat");
  try {
    const card = wrapper.get('[aria-label="实验运行"]');
    expect(card.text()).toContain("559");
    expect(card.text()).toContain("92,160");
    expect(requests.some(({ url }) => url === "/api/assistant/chat")).toBe(false);
    await card.findAll("button").find(button => button.text() === "分析结果")!.trigger("click");
    await flushPromises();
    expect(requests.find(({ url }) => url === "/api/assistant/chat")?.body?.targets).toEqual([{ run_id: run.run_id }]);
    expect(wrapper.get('[aria-label="本轮实测"]').text()).toContain("192");
  } finally { wrapper.unmount(); urlStub.mockRestore(); }
});

test("两张成功卡片可选择同一组 A/B，交换后重新读取；不提交实验", async () => {
  const urlStub = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:test");
  const ids = ["run-a", "run-b"];
  const requests: { url: string; body?: { targets?: { run_id: string }[] } }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({ url, body });
    if (url === history) return Response.json({ items: [meta] });
    if (url === history + "/run-chat") return Response.json({ ...meta, messages: ids.map((id, i) => ({
      message_id: "experiment-" + i, turn_id: "turn-" + i, role: "assistant", status: "completed",
      content: "", run_id: id, action_id: "action-" + i,
    })) });
    if (url.endsWith("/outputs/png-1")) return new Response("fixture", { headers: { "Content-Type": "image/png" } });
    if (url.startsWith("/api/runs/")) return Response.json({ ...run, run_id: url.split("/").pop(), status: "succeeded", error: null,
      outputs: [{ file_id: "png-1", label: "产物" }] });
    if (url === "/api/assistant/measurements") {
      const targets = body.targets as { run_id: string }[];
      const items = targets.map(({ run_id }) => ({
        run_id, source: { ...canny, file_id: "png-1", algorithm_id: "canny", algorithm_version: "1" },
        size: { width: 10, height: 10 }, region: { x: 0, y: 0, width: 10, height: 10 },
        metrics: { edge_pixels: { value: run_id === "run-a" ? 0 : 12, unit: "px" } }, histograms: {},
      }));
      const added = targets[0].run_id === "run-a" ? 12 : 0;
      return Response.json({ items, comparison: { scope: "binary_mask", attribution: { kind: "same_parameters" },
        metrics: { added_pixels: { value: added, unit: "px" }, removed_pixels: { value: 12 - added, unit: "px" },
          net_pixels: { value: 2 * added - 12, unit: "px" } } } });
    }
    return Response.json({ items: [] });
  }));
  const { wrapper } = await entry("run-chat");
  const click = (label: string) => wrapper.findAll("button").find(button => button.text() === label)!.trigger("click");
  const pair = () => wrapper.get('[aria-label="实验对比"]');
  try {
    await vi.waitFor(() => expect(wrapper.findAll("button").filter(button => button.text() === "加入对比")).toHaveLength(2));
    for (const id of ids) {
      const buttons = wrapper.get("#result-" + id).findAll("button");
      expect(buttons.map(button => button.text())).toContain("加入对比");
      await buttons.find(button => button.text() === "加入对比")!.trigger("click");
    }
    await click("查看对比");
    await flushPromises();
    expect(pair().text()).toMatch(/新增白边缘\s*12/);
    expect(pair().findAll("img")).toHaveLength(2);
    await click("交换 A / B");
    await flushPromises();
    expect(pair().text()).toMatch(/消失白边缘\s*12/);
    expect(requests.filter(item => item.body?.targets?.length === 2).map(item => item.body!.targets)).toEqual([
      [{ run_id: "run-a" }, { run_id: "run-b" }], [{ run_id: "run-b" }, { run_id: "run-a" }],
    ]);
    expect(requests.some(({ url }) => url.startsWith(actions) || url === "/api/assistant/chat")).toBe(false);
  } finally { wrapper.unmount(); urlStub.mockRestore(); }
});
