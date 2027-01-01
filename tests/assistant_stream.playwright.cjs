const assert = require("node:assert/strict");
const { randomUUID } = require("node:crypto");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [direct, proxy, screenshots] = process.argv.slice(2);
for (const address of [direct, proxy]) assert.match(address, /^http:\/\/127\.0\.0\.1:\d+$/);
const password = process.env.QA_STUDENT;
assert(password && screenshots, "Set QA_STUDENT from the isolated seed; pass screenshot directory");
const chat = "/api/assistant/chat";
const history = "/api/assistant/conversations";
const first = "先区分强边与弱边。";
const last = "教学示例结束。";

async function auth(base) {
  const response = await fetch(base + "/api/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ login: "s01", password }),
  });
  assert.equal(response.status, 200);
  return { Authorization: "Bearer " + (await response.json()).access_token };
}

async function transcript(base, authorization, id) {
  const response = await fetch(`${base}${history}/${id}`, { headers: authorization });
  assert.equal(response.status, 200);
  return (await response.json()).messages;
}

async function wire(base, authorization) {
  const start = performance.now();
  const response = await fetch(base + chat, {
    headers: { ...authorization, "Content-Type": "application/json", Accept: "text/event-stream" }, method: "POST",
    body: JSON.stringify({ turn_id: randomUUID(), message: "助教流代理如何分段？" }),
  });
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type"), /^text\/event-stream/);
  let pending = "", text = "", firstAt, id, terminal;
  const decoder = new TextDecoder();
  for await (const bytes of response.body) {
    pending += decoder.decode(bytes, { stream: true });
    let end;
    while ((end = pending.indexOf("\n\n")) !== -1) {
      const frame = pending.slice(0, end);
      pending = pending.slice(end + 2);
      if (!frame.startsWith("event: ")) continue;
      const [event, data] = frame.split("\n");
      const payload = JSON.parse(data.slice(6));
      id ??= payload.conversation_id;
      if (event === "event: message.delta") {
        text += payload.text;
        firstAt ??= performance.now();
      }
      if (event === "event: turn.completed") terminal = payload.status;
    }
  }
  assert.equal(terminal, "completed");
  assert(text.startsWith(first) && text.includes(last));
  assert(performance.now() - firstAt > 1000, "response buffered until completion");
  const saved = (await transcript(base, authorization, id)).at(-1);
  assert.equal(saved.content, text);
  assert.equal(saved.status, terminal);
  console.log(`${base} wire: first ${Math.round(firstAt - start)}ms, total ${Math.round(performance.now() - start)}ms; G2 exact`);
}

(async () => {
  const directAuth = await auth(direct);
  await Promise.all([wire(direct, directAuth), wire(proxy, directAuth)]);
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
    const errors = [], sends = [], outside = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("https://invalid.example/**", async route => { outside.push(route.request().url()); await route.abort(); });
    page.on("request", request => {
      if (request.method() === "POST" && new URL(request.url()).pathname === chat) {
        sends.push({ path: new URL(request.url()), body: request.postDataJSON() });
      }
    });
    await page.goto(proxy + "/assistant?chat=new");
    await page.locator("[name=login]").fill("s01");
    await page.locator("[name=password]").fill(password);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    const input = page.getByRole("textbox", { name: "问题" });
    const stop = page.getByRole("button", { name: "停止生成", exact: true });
    const assistant = page.locator("article.assistant").last();
    const newChat = () => page.goto(proxy + "/assistant?chat=new");
    async function ask(question) {
      await input.fill(question);
      await input.press("Enter");
      await assistant.getByText(first, { exact: true }).waitFor();
      assert.equal(await assistant.getByText(last, { exact: true }).count(), 0);
    }
    await input.fill("长回答如何区分强弱边？");
    await input.press("Shift+Enter");
    await input.press("End");
    assert((await input.inputValue()).endsWith("\n"));
    assert.equal(sends.length, 0);
    await input.press("Enter");
    await assistant.getByText(first, { exact: true }).waitFor();
    await stop.focus();
    assert(await stop.evaluate(el => el === document.activeElement));
    await page.screenshot({ path: join(screenshots, "36-streaming-375.png") });
    await assistant.getByText(last, { exact: true }).waitFor();
    await page.waitForURL(url => url.searchParams.has("chat") && url.searchParams.get("chat") !== "new");
    const normalId = new URL(page.url()).searchParams.get("chat");
    assert(await input.evaluate(el => el.getBoundingClientRect().bottom <= innerHeight));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 375);
    assert(await assistant.locator("pre").evaluate(el => el.scrollWidth > el.clientWidth));
    assert.equal(await assistant.locator("math").count(), 2);
    assert.equal(await assistant.locator("img, a[href*=javascript]").count(), 0);
    await assistant.getByText(first, { exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(screenshots, "36-markdown-375.png") });

    await newChat();
    await ask("停止中断样例如何验证？");
    const stopResponse = page.waitForResponse(r => new URL(r.url()).pathname.endsWith("/stop"));
    await stop.click();
    const stopped = await (await stopResponse).json();
    await assistant.getByText("已停止生成。", { exact: true }).waitFor();
    const saved = (await transcript(proxy, directAuth, stopped.conversation_id)).at(-1);
    assert.equal(saved.content.trim(), first);
    assert.equal(saved.status, "stopped");
    assert.equal(stopped.turn_id, sends.at(-1).body.turn_id);
    await page.screenshot({ path: join(screenshots, "36-stopped-375.png") });
    await page.goto(proxy + "/assistant?chat=" + stopped.conversation_id);
    await assistant.getByText("已停止生成。", { exact: true }).waitFor();
    await input.fill("停止后可以继续解释吗？");
    await input.press("Enter");
    await assistant.getByText(last, { exact: true }).waitFor();
    assert.equal(sends.at(-1).body.conversation_id, stopped.conversation_id);

    await newChat();
    const disconnected = "掉线中断样例如何恢复？";
    await ask(disconnected);
    const list = await (await fetch(proxy + history, { headers: directAuth })).json();
    const id = list.items.find(item => item.title === disconnected).conversation_id;
    const sent = sends.length;
    await page.goto(proxy + "/assistant?chat=" + normalId);
    await assistant.getByText(last, { exact: true }).waitFor();
    await page.goto(proxy + "/assistant?chat=" + id);
    await assistant.getByText("已停止生成。", { exact: true }).waitFor({ timeout: 8000 });
    assert.equal(sends.length, sent, "navigation must not replay a POST");
    assert.equal(await page.locator("article.assistant").count(), 1);

    await newChat();
    await ask("删除中断样例还会回来吗？");
    await page.getByRole("button", { name: "删除", exact: true }).click();
    await page.getByRole("button", { name: "确认删除", exact: true }).click();
    await page.getByRole("heading", { name: "向助教提问" }).waitFor();
    assert.equal(await page.locator("article").count(), 0);

    // Exercise the deployed 60-second wall-clock limit, not a shortened configuration.
    const started = performance.now();
    await ask("超时样例何时结束？");
    await assistant.getByText("回答未完成，可以继续提问。", { exact: true }).waitFor({ timeout: 70000 });
    const elapsed = performance.now() - started;
    assert(elapsed >= 59000 && elapsed < 67000, `timeout took ${Math.round(elapsed)}ms`);
    await input.fill("超时后能继续回答吗？");
    await input.press("Enter");
    await assistant.getByText(last, { exact: true }).waitFor();
    assert(sends.every(({ path }) => !path.search));
    assert.deepEqual(errors, []);
    assert.deepEqual(outside, []);
    console.log(`Edge 375px: keyboard, Markdown/KaTeX, stop, switch, reconnect, delete, ${Math.round(elapsed)}ms timeout and continuation passed`);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
