const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots] = process.argv.slice(2);
const { QA_STUDENT, QA_TEACHER } = process.env;
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(QA_STUDENT && QA_TEACHER && screenshots, "Set QA_STUDENT and QA_TEACHER for the isolated seed");

const edge = "cv-09-edge";
const canny = "cv-11-canny";
const versions = "/api/cases/" + edge + "/versions";
const title = "双阈值边缘分档和灰度响应的完整修订课程".repeat(4);
const headers = { "Content-Type": "application/json" };

async function reviseCase() {
  const login = await fetch(base + "/api/login", {
    method: "POST", headers, body: JSON.stringify({ login: "t01", password: QA_TEACHER }),
  });
  assert.equal(login.status, 200);
  const auth = { ...headers, Authorization: "Bearer " + (await login.json()).access_token };
  const original = await fetch(base + versions + "/1", { headers: auth }).then(response => response.json());
  if (original.current_version === 2) return 2;
  assert.equal(original.current_version, 1);
  const result = await fetch(base + versions, {
    method: "POST", headers: auth, body: JSON.stringify({ ...original, title, base_version: 1 }),
  });
  assert.equal(result.status, 201);
  return (await result.json()).version;
}

(async () => {
  const current = await reviseCase();
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
    const sent = [], errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (request.method() === "POST" && new URL(request.url()).pathname === "/api/assistant/chat") {
        sent.push(request.postDataJSON());
      }
    });
    await page.goto(base + "/cases/" + edge + "/versions/1");
    await page.locator("[name=login]").fill("s01");
    await page.locator("[name=password]").fill(QA_STUDENT);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    const experiment = page.getByRole("link", { name: "启动实验" });
    const experimentUrl = new URL(await experiment.getAttribute("href"), base);
    assert.equal(experimentUrl.pathname, "/cases/" + edge + "/versions/1/experiments");
    assert(experimentUrl.searchParams.get("sample"));
    await page.getByRole("link", { name: "问助教" }).click();
    const input = page.getByRole("textbox", { name: "问题" });
    const select = page.getByRole("combobox", { name: "引用案例" });
    const remove = page.getByRole("button", { name: /^移除 .* v1$/ });
    await remove.waitFor();
    assert.equal(await input.inputValue(), "");
    assert.equal(sent.length, 0);
    await remove.focus();
    await remove.press("Enter");
    assert(await select.evaluate(element => element === document.activeElement));
    await select.selectOption(edge);
    await select.selectOption(canny);
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth === innerWidth);
    const versionsStayOnOneLine = () => page.locator(".case-version").evaluateAll(elements => elements.length === 2
      && elements.every(element => getComputedStyle(element).whiteSpace === "nowrap"));
    assert(await fits());
    assert(await versionsStayOnOneLine());
    assert(await input.evaluate(element => element.getBoundingClientRect().bottom <= innerHeight));
    const question = "比较 09 和 11 的双阈值：中间强度的弱边怎么处理？";
    await input.fill(question);
    await page.screenshot({ path: join(screenshots, "38-compose-375.png") });
    await input.press("Enter");
    const sources = page.getByRole("navigation", { name: "课程依据" });
    await sources.waitFor();
    assert(await versionsStayOnOneLine());
    assert.deepEqual(sent[0].cases, [{ case_id: edge, version: current }, { case_id: canny, version: 1 }]);
    const cases = [[edge, current, "将差值分成三档"], [canny, 1, "从强边出发追踪弱边"]];
    for (const [caseId, version, locator] of cases) {
      const source = sources.getByRole("link", { name: new RegExp(locator) });
      await source.focus();
      assert(await source.evaluate(element => element === document.activeElement));
      const opened = page.waitForEvent("popup");
      await source.press("Enter");
      const popup = await opened;
      const heading = popup.getByRole("heading", { name: new RegExp(locator) });
      await heading.waitFor();
      await popup.waitForFunction(() => document.activeElement?.id === location.hash.slice(1));
      assert.equal(new URL(popup.url()).pathname, "/cases/" + caseId + "/versions/" + version);
      assert.equal(await heading.getAttribute("id"), new URL(popup.url()).hash.slice(1));
      assert(await heading.evaluate(element => {
        const rect = element.getBoundingClientRect();
        return rect.top >= 0 && rect.bottom < innerHeight;
      }));
      if (caseId === canny) await popup.screenshot({ path: join(screenshots, "38-lecture-375.png") });
      await popup.close();
    }
    assert(await fits());
    assert.equal(await page.getByRole("button", { name: /^移除 / }).count(), 0);
    await sources.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(screenshots, "38-citations-375.png") });
    const chatUrl = new URL(page.url());
    await input.fill("什么是机器视觉？");
    await input.press("Enter");
    await page.locator("article.assistant").last().getByText("教学示例结束。").waitFor();
    await input.evaluate(element => element.focus());
    assert.equal(sent[1].cases, undefined);
    assert.equal(sent[1].conversation_id, chatUrl.searchParams.get("chat"));
    await page.reload();
    await page.getByText("当前资料", { exact: true }).waitFor();
    assert.equal(await sources.count(), 0);
    assert.equal(errors.length, 0, errors.join("\n"));
    console.log("38: two real C1 anchors focused in Edge, page fits at 375px, only current materials on reopen");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
