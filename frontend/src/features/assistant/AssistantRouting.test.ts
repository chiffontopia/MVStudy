// @vitest-environment jsdom
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import { RouterView } from "vue-router";
import router from "../../router";
import { currentActor, setToken, signOut, type Actor } from "../platform";

const historyUrl = "/api/assistant/conversations";
const actor: Actor = { user_id: "alice", display_name: "Alice", role_id: "student", permissions: [], classes: [] };

async function visit(path: string, identity: Actor | null = actor, overrides: Record<string, Response> = {}) {
  vi.stubGlobal("scrollTo", () => {});
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (overrides[url]) return overrides[url].clone();
    if (url === historyUrl) return Response.json({ items: [] });
    if (url === "/api/health") return Response.json({ status: "ok" });
    throw new Error("Unexpected request: " + url);
  }));
  if (identity) {
    setToken("route-test");
    currentActor.value = identity;
  }
  await router.push(path);
  const page = mount(RouterView, { attachTo: document.body, global: { plugins: [router] } });
  await vi.dynamicImportSettled();
  await flushPromises();
  return page;
}

enableAutoUnmount(afterEach);
afterEach(() => { signOut(); vi.unstubAllGlobals(); });

test("正式入口默认进入新对话，不创建会话", async () => {
  const page = await visit("/assistant");
  expect(page.get('textarea[aria-label="问题"]').isVisible()).toBe(true);
  expect(page.text()).toContain("暂无会话");
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(historyUrl, expect.anything());
});

test("登录前保留教师旧入口原地址，登录后跳到同一工具和查询", async () => {
  const from = "/teacher/assistant?tab=review&submission_id=s1&file_id=f1#work";
  const page = await visit(from, null);
  expect(router.currentRoute.value.path).toBe("/login");
  expect(router.currentRoute.value.query.redirect).toBe(from);
  currentActor.value = actor;
  await router.push(from);
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe("/assistant?tab=review&submission_id=s1&file_id=f1#work");
  expect(page.text()).toContain("当前账号无权评审作业");
});

test("会话工具入口保留来源，退出工具时回到原对话", async () => {
  const original = "/assistant?chat=c17";
  const page = await visit(original, actor, {
    [historyUrl + "/c17"]: Response.json({ conversation_id: "c17", title: "原会话", messages: [] }),
  });
  const trigger = page.get('button[aria-haspopup="dialog"]');
  expect(trigger.text()).toBe("工具");
  await page.get('a[href="/assistant?tab=review&chat=c17"]').trigger("click");
  await flushPromises();
  expect(page.get('textarea[aria-label="待评审代码"]').isVisible()).toBe(true);
  expect(page.text()).toContain("平台在线");
  expect(page.text()).not.toContain("班级学情");
  await page.get('a[href="/assistant?chat=c17"]').trigger("click");
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe(original);
  expect(page.get("h1").text()).toBe("原会话");
});

test("评审深链优先按所选对象分流，返回粘贴评审保留来源会话", async () => {
  const teacher = { ...actor, role_id: "teacher", permissions: ["grade.write"] };
  const page = await visit("/assistant?tab=ask&chat=c17&submission_id=s1&file_id=f1&file_id=f2", teacher);
  expect(page.get('button[aria-pressed="true"]').text()).toContain("代码评审");
  expect(page.text()).toContain("作业链接不完整");
  expect(fetch).toHaveBeenCalledTimes(1);
  await page.get('a[href="/assistant?tab=review&chat=c17"]').trigger("click");
  await flushPromises();
  expect(page.get('textarea[aria-label="待评审代码"]').isVisible()).toBe(true);
  expect(page.get('a[href="/assistant?chat=c17"]').text()).toBe("返回聊天");
});

test.each([
  { ...actor, permissions: ["analytics.read"] },
  { ...actor, role_id: "teacher", permissions: ["grade.write"] },
])("学情入口要求角色和权限，直达链接也不会查询班级 ($role_id)", async identity => {
  const page = await visit("/assistant", identity);
  expect(page.find('a[href="/assistant?tab=stats"]').exists()).toBe(false);
  await router.push("/assistant?tab=stats");
  await flushPromises();
  expect(page.text()).not.toContain("班级学情");
  expect(vi.mocked(fetch).mock.calls.map(([url]) => url)).toEqual([historyUrl, "/api/health"]);
});
