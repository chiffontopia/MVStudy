const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots, mode] = process.argv.slice(2);
const ticket = require.main === module ? 46 : 47;
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(process.env.QA_STUDENT && process.env.P0QA_PYTHON && screenshots);
const button = (view, name) => view.getByRole("button", { name, exact: true });
const cards = page => page.getByRole("region", { name: "实验运行", exact: true });
const panel = page => page.getByRole("complementary", { name: "编辑实验" });
const stop = page => button(page, "停止生成");
const reply = page => page.locator("article.assistant").last();
const history = "/api/assistant/conversations";
const startText = "从强边出发，弱边需要与强边连通才保留。";
const endText = "左侧弱边连到上方强边，右侧孤立弱边消失。";
const pauseText = "先保存这段关于强边的说明。";
const lateText = "这一段不应出现在已停止的回复中。";
const desktopSize = { width: 1440, height: 950 };
const mobileSize = { width: 375, height: 812 };

async function login(page, path = "/assistant?chat=new", account = "s01") {
  await page.goto(base + path);
  await page.locator("[name=login]").fill(account);
  await page.locator("[name=password]").fill(account === "t01" ? process.env.QA_TEACHER : process.env.QA_STUDENT);
  await button(page, "登录").click();
  await page.getByRole("textbox", { name: "问题" }).waitFor();
}

async function ask(page, question) {
  const input = page.getByRole("textbox", { name: "问题" });
  await input.fill(question);
  await input.press("Enter");
}

async function api(page, path, options) {
  const token = await page.evaluate(() => localStorage.getItem("mvstudy.access_token"));
  return page.request.fetch(base + path, { ...options, headers: { Authorization: "Bearer " + token } });
}

async function items(page, path) {
  const response = await api(page, path);
  assert(response.ok(), `GET ${path}: ${response.status()}`);
  return (await response.json()).items;
}

async function screenshot(locator, name) {
  await locator.screenshot({ path: join(screenshots, ticket + "-" + name + ".png") });
}

async function output(page, card, name) {
  const pending = page.waitForEvent("download");
  await button(card, "下载 PNG").click();
  const path = join(screenshots, ticket + "-" + name + ".png");
  await (await pending).saveAs(path);
  return path;
}

function pngCounts(before, after) {
  return JSON.parse(python(`
from PIL import Image
import json, sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    assert a.size == b.size == (384, 240)
    counts = [[sum(pixel == 255 for pixel in image.crop((x, 0, y, 240)).getdata())
               for x, y in [(0, 192), (192, 384), (0, 384)]] for image in (a, b)]
    print(json.dumps([counts,
        sum(x == 0 and y == 255 for x, y in zip(a.getdata(), b.getdata())),
        sum(x == 255 and y == 0 for x, y in zip(a.getdata(), b.getdata()))]))
`, before, after));
}

function python(script, ...args) {
  const result = spawnSync(process.env.P0QA_PYTHON, ["-c", script, ...args], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

async function confirm(page, source, index) {
  await button(source, "核对并运行").click();
  const dialog = page.getByRole("dialog", { name: "核对实验方案" });
  await dialog.getByText("50", { exact: true }).waitFor();
  await dialog.getByText(index === 0 ? "150" : "80", { exact: true }).waitFor();
  await screenshot(page, `confirm-${index + 1}`);
  await button(dialog, "确认运行").click();
  const card = cards(page).nth(index);
  await card.getByText("已完成", { exact: true }).waitFor();
  await card.locator("img").waitFor();
  await button(card, "加入对比").waitFor();
  return card;
}

async function inspectPair(page, region) {
  const images = region.locator(".pair img");
  await images.nth(1).waitFor();
  assert.deepEqual(await images.evaluateAll(nodes => Promise.all(nodes.map(async image => {
    await image.decode();
    return [image.naturalWidth, image.naturalHeight];
  }))), [[384, 240], [384, 240]]);
  assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
}

async function faults(browser) {
  const page = await browser.newPage({ viewport: mobileSize });
  await login(page);
  await ask(page, "停止后还会写入吗？");
  await reply(page).getByText(pauseText, { exact: true }).waitFor();
  const stoppedUrl = page.url();
  await button(page, "停止生成").click();
  await reply(page).getByText("已停止生成。", { exact: true }).waitFor();
  await screenshot(page, "stopped-375");
  await page.reload();
  await reply(page).getByText("已停止生成。", { exact: true }).waitFor();
  await reply(page).getByText(pauseText, { exact: true }).waitFor();
  assert.equal(await page.getByText(lateText).count(), 0);
  await ask(page, "停止后怎么继续？");
  await reply(page).getByText("可以继续提问；未完成的回复不作依据。", { exact: true }).waitFor();

  await page.goto(base + "/assistant?chat=new");
  await ask(page, "断开后还会写入吗？");
  await reply(page).getByText(pauseText, { exact: true }).waitFor();
  const disconnectedUrl = page.url();
  await page.goto(stoppedUrl);
  await reply(page).getByText("可以继续提问；未完成的回复不作依据。", { exact: true }).waitFor();
  await page.goto(disconnectedUrl);
  await reply(page).getByText("已停止生成。", { exact: true }).waitFor();

  await page.goto(base + "/assistant?chat=new");
  await ask(page, "上游掉线时如何恢复？");
  await reply(page).getByText("回答未完成，可以继续提问。", { exact: true }).waitFor();
  await page.reload();
  await reply(page).getByText("回答未完成，可以继续提问。", { exact: true }).waitFor();
  await reply(page).getByText(pauseText, { exact: true }).waitFor();
  await ask(page, "停止后怎么继续？");
  await reply(page).getByText("可以继续提问；未完成的回复不作依据。", { exact: true }).waitFor();

  await page.goto(base + "/assistant?chat=new");
  await ask(page, "删除后还会写入吗？");
  await reply(page).getByText(pauseText, { exact: true }).waitFor();
  const deleted = new URL(page.url()).searchParams.get("chat");
  await button(page, "删除").click();
  await button(page, "确认删除").click();
  await page.getByRole("heading", { name: "向助教提问" }).waitFor();
  // Wait beyond the fixture's last chunk; a late callback cannot resurrect G2.
  await new Promise(resolve => setTimeout(resolve, 2700));
  assert.equal((await api(page, history + "/" + deleted)).status(), 404);
  assert(!(await items(page, history)).some(item => item.conversation_id === deleted));
}

async function lostConfirmationAndChart(browser) {
  // Separate account/conversation: no extra run in the two-run teaching path.
  const page = await browser.newPage({ viewport: mobileSize, acceptDownloads: true });
  await login(page, "/assistant?chat=new", "s02");
  const before = (await items(page, "/api/runs")).length;
  await page.getByRole("combobox", { name: "引用案例" }).selectOption("cv-10-equalize");
  await button(page.locator(".chat-compose"), "准备实验").click();
  const input = join(screenshots, "46-fixture-equalize.png");
  python("from PIL import Image; import sys; im=Image.new('L',(80,80)); im.putdata([100]*3200+[128]*3200); im.save(sys.argv[1])", input);
  await panel(page).getByLabel("选择图片").setInputFiles(input);
  await panel(page).getByRole("img", { name: "当前实验输入预览" }).waitFor();
  await panel(page).locator('input[data-field="strength"]').fill("100");
  await button(panel(page), "核对并运行").click();
  const recovered = [];
  let confirmation, original;
  page.on("request", request => {
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname.startsWith("/api/assistant/actions/")) recovered.push(url.pathname);
  });
  await page.route("**/api/assistant/actions/*/confirm", async route => {
    confirmation = new URL(route.request().url()).pathname;
    const response = await route.fetch();
    assert.equal(response.status(), 202);
    original = (await response.json()).run_id;
    await route.abort();
  }, { times: 1 });
  await page.route(/\/api\/runs\/run_[^/?]+$/, route => route.abort(), { times: 1 });
  await button(page.getByRole("dialog", { name: "核对实验方案" }), "确认运行").click();
  const card = cards(page);
  await button(card, "重查状态").click();
  await card.getByText("已完成", { exact: true }).waitFor();
  assert.equal(await card.locator("code").innerText(), original);
  assert.deepEqual(recovered, [confirmation.replace(/\/confirm$/, "")]);
  assert.equal((await items(page, "/api/runs")).length, before + 1);
  const path = await output(page, card, "equalize-output");
  assert.deepEqual(JSON.parse(python("from PIL import Image; from collections import Counter; import sys,json; print(json.dumps(Counter(Image.open(sys.argv[1]).getdata())))", path)),
    { 0: 3200, 255: 3200 });
  const chart = card.locator("figure").filter({ hasText: "输出灰度直方图" });
  await chart.locator("summary").click();
  await chart.getByText("灰度 255：3,200 像素", { exact: true }).waitFor();
  await chart.getByText("灰度 0：3,200 像素", { exact: true }).waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  await chart.scrollIntoViewIfNeeded();
  await screenshot(page, "histogram-375");
  await page.setViewportSize(desktopSize);
  assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  await screenshot(chart, "histogram-desktop");
  const conversation = page.url();
  await page.goto(base + "/assistant?chat=new");
  assert.equal(await cards(page).count(), 0);
  await page.goto(conversation);
  await cards(page).getByText("已完成", { exact: true }).waitFor();
  assert.equal(await cards(page).locator("code").innerText(), original);
  console.log("Separate fault/graph case: lost 202, exact action recovery, A3 retry, switch/return, 0/255 × 3200 histogram");
}

async function disabledCompatibility(browser) {
  const student = await browser.newPage({ viewport: mobileSize });
  await login(student);
  const before = (await items(student, history)).length;
  await ask(student, "关闭聊天模型后还可读课程吗？");
  await student.getByText("聊天模型尚未启用。可保留问题，稍后重试。", { exact: true }).waitFor();
  assert.equal((await items(student, history)).length, before);
  await button(student, "工具").click();
  await student.getByRole("link", { name: "课程问答", exact: true }).click();
  await student.getByRole("heading", { name: "回答与出处" }).waitFor();
  const caseVersion = { case_id: "cv-11-canny", version: 1 };
  const turn = (page, data) => api(page, "/api/assistant/turns", { method: "POST", data });
  const question = await turn(student, { ...caseVersion, intent: "question", message: "Canny 强边与弱边如何连通？" });
  assert.equal(question.status(), 200);
  assert((await question.json()).result.citations.length > 0);
  const png = python("from PIL import Image; from io import BytesIO; import base64; im=Image.new('L',(16,16)); out=BytesIO(); im.save(out, 'PNG'); print(base64.b64encode(out.getvalue()).decode())");
  const file = await api(student, "/api/files", { method: "POST", multipart: {
    file: { name: "legacy-input.png", mimeType: "image/png", buffer: Buffer.from(png.trim(), "base64") },
  } });
  assert.equal(file.status(), 201);
  const run = await turn(student, { ...caseVersion, intent: "run", message: "运行 Canny",
    algorithm_id: "canny", algorithm_version: "1", input_file_id: (await file.json()).file_id, params: {} });
  assert.equal(run.status(), 200);
  const { state, result } = await run.json();
  assert.equal(state, "submitted");
  let outputFile;
  for (let i = 0; i < 30; i++) {
    const query = await turn(student, { intent: "run_status", message: "查询运行状态", run_id: result.run_id });
    assert.equal(query.status(), 200);
    const status = (await query.json()).result;
    assert.notEqual(status.status, "failed");
    if (status.status === "succeeded") { outputFile = status.outputs[0].file_id; break; }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  assert(outputFile);
  assert.deepEqual([...(await (await api(student, `/api/runs/${result.run_id}/outputs/${outputFile}`)).body()).subarray(0, 4)], [137, 80, 78, 71]);

  const teacher = await browser.newPage({ viewport: desktopSize });
  await login(teacher, "/assistant", "t01");
  await button(teacher, "工具").click();
  await teacher.getByRole("link", { name: "班级学情", exact: true }).click();
  await teacher.waitForURL(url => url.searchParams.get("tab") === "stats");
  const stats = await turn(teacher, { intent: "analytics", message: "查看班级完成率", class_id: "c1",
    from: "2020-01-01T00:00:00Z", to: "2099-01-01T00:00:00Z" });
  assert.equal(stats.status(), 200);
  assert.equal((await stats.json()).state, "completed");
  await teacher.goto(base + "/reviews");
  const review = await api(teacher, "/api/reviews", { method: "POST", data: { source: "print(threshold)" } });
  assert.equal(review.status(), 201);
  const report = await review.json();
  assert.equal(report.execution_performed, false);
  assert(report.findings.length);
  assert.equal((await api(teacher, "/api/reviews/" + report.review_id)).status(), 200);
  await screenshot(student, "legacy-no-model-375");
  console.log("Model off: no new G2 history, legacy deep links, Q1 citation, G1→CPU→PNG, static review, authorized E2");

  const runPath = "/cases/cv-11-canny/versions/1";
  const detail = await (await api(student, "/api" + runPath)).json();
  const sample = detail.materials.find(item => item.kind === "dataset");
  await student.goto(base + runPath + "/experiments?" + new URLSearchParams({ sample: sample.material_id, q: "Canny" }));
  await student.getByRole("img", { name: "输入预览", exact: true }).waitFor();
  await button(student, "运行算法").click();
  const download = student.getByRole("link", { name: "下载结果", exact: true });
  await download.waitFor();
  const currentRun = await student.locator(".results code").innerText();
  await student.reload();
  await download.waitFor();
  assert.equal(await student.locator(".results code").innerText(), currentRun);
  assert.deepEqual(await student.getByRole("img", { name: "结果", exact: true }).evaluate(async image => {
    await image.decode();
    return [image.naturalWidth, image.naturalHeight];
  }), [384, 240]);
  const pending = student.waitForEvent("download");
  await download.click();
  assert.equal((await pending).suggestedFilename(), currentRun + ".png");
  await screenshot(student, "standalone-run-restored-375");
  await student.getByRole("link", { name: "返回案例详情" }).click();
  await student.waitForURL(url => url.pathname === runPath && url.searchParams.get("q") === "Canny");
  console.log("Standalone online experiment: C1 sample → worker → download; same run after refresh, filter on return");
}

module.exports = { base, screenshots, mode, chromium, button, cards, panel, stop, reply, desktopSize, mobileSize,
  login, ask, items, screenshot, output, pngCounts, confirm, inspectPair };

if (require.main === module) (async () => {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge", headless: true });
  try {
    if (mode === "--disabled") {
      assert(process.env.QA_TEACHER, "Set QA_TEACHER for the disabled compatibility pass");
      await disabledCompatibility(browser);
      return;
    }
    const page = await browser.newPage({ viewport: desktopSize, acceptDownloads: true });
    const errors = [], sent = [], submissions = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (request.method() !== "POST") return;
      const path = new URL(request.url()).pathname;
      if (path === "/api/assistant/chat") sent.push(request.postDataJSON());
      if (path === "/api/runs" || path.endsWith("/confirm")) submissions.push(path);
    });
    await login(page);
    const baseline = new Set((await items(page, "/api/runs")).map(item => item.run_id));
    assert.equal((await items(page, "/api/cases")).length, 15);
    const firstQuestion = "同样暗的两条边为什么只留一条";
    await ask(page, firstQuestion);
    await reply(page).getByText(startText, { exact: true }).waitFor();
    const firstAt = performance.now();
    assert.equal(sent[0].message, firstQuestion);
    assert.equal(sent[0].cases, undefined);
    assert.equal(await reply(page).getByText(endText).count(), 0);
    await stop(page).waitFor();
    await screenshot(page, "midstream-desktop");
    await reply(page).getByText(endText, { exact: true }).waitFor();
    const splitMs = Math.round(performance.now() - firstAt);
    assert(splitMs > 1000, "Nginx must expose early text before terminal output");
    await stop(page).waitFor({ state: "hidden" });
    const conversation = new URL(page.url());
    const id = conversation.searchParams.get("chat");
    const citation = reply(page).getByRole("link", { name: /从强边出发追踪弱边/ });
    assert.match(await citation.getAttribute("href"), /cv-11-canny.*#.+/);
    const [lecture] = await Promise.all([page.waitForEvent("popup"), citation.click()]);
    await lecture.getByText(/强响应是起点，中间强度的响应需要与强边连通才保留/).waitFor();
    await screenshot(lecture, "lecture-desktop");
    await lecture.close();

    await button(reply(page), "准备实验").click();
    await button(panel(page), "使用课程样图").click();
    await panel(page).getByRole("img", { name: "当前实验输入预览" }).waitFor();
    assert.equal(await panel(page).getByRole("spinbutton", { name: "低阈值" }).inputValue(), "50");
    assert.equal((await items(page, "/api/runs")).length, baseline.size);
    const a = await confirm(page, panel(page), 0);
    await a.getByText("559 像素", { exact: true }).waitFor();
    const pngA = await output(page, a, "output-50-150");

    await ask(page, "右半区有多少边缘像素？");
    const measured = reply(page).getByRole("region", { name: "本轮实测", exact: true });
    await measured.getByText("0 像素", { exact: true }).waitFor();
    assert.match(await measured.innerText(), /x \[192, 384\).*分母：46,080/s);
    await reply(page).getByText("右半区有 0 个白边缘像素。", { exact: true }).waitFor();
    await stop(page).waitFor({ state: "hidden" });
    await screenshot(measured, "right-half-desktop");

    await ask(page, "降低高阈值呢");
    const proposal = reply(page).getByRole("region", { name: "实验方案", exact: true });
    await proposal.getByText("建议：高阈值 80", { exact: true }).waitFor();
    assert.match(await proposal.innerText(), /高阈值\s*150/);
    assert.equal((await items(page, "/api/runs")).length, baseline.size + 1);
    assert.equal(submissions.length, 1);
    await button(proposal, "采用建议").click();
    assert.match(await proposal.innerText(), /低阈值\s*50[\s\S]*高阈值\s*80/);
    assert.equal((await items(page, "/api/runs")).length, baseline.size + 1);
    const b = await confirm(page, panel(page), 1);
    await b.getByText("1,033 像素", { exact: true }).waitFor();
    const pngB = await output(page, b, "output-50-80");
    const counted = pngCounts(pngA, pngB);
    assert.deepEqual(counted, [[[559, 0, 559], [559, 474, 1033]], 474, 0]);
    const ids = await cards(page).locator("code").allTextContents();

    await button(a, "加入对比").click();
    await button(b, "加入对比").click();
    await button(page, "查看对比").click();
    const manual = page.getByRole("region", { name: "实验对比", exact: true });
    await manual.getByText("唯一改动：高阈值 150 → 80", { exact: true }).waitFor();
    await inspectPair(page, manual);
    await screenshot(manual, "pair-desktop");
    await button(manual, "关闭对比").click();
    await ask(page, "对比这两次右半区");
    const pair = reply(page).getByRole("region", { name: "本轮实测对比", exact: true });
    await pair.getByRole("heading", { name: "本轮实测对比 · 右半区", exact: true }).waitFor();
    await pair.getByText("新增白边缘", { exact: true }).waitFor();
    assert.match(await pair.innerText(), /新增白边缘\s*474 像素/);
    await reply(page).getByText(/右半区从 0 到 474，新增 474/).waitFor();
    await stop(page).waitFor({ state: "hidden" });
    await page.setViewportSize(mobileSize);
    await inspectPair(page, pair);
    await pair.evaluate(node => node.scrollIntoView({ block: "start" }));
    await screenshot(page, "pair-375");
    assert.deepEqual(sent.at(-1).targets.map(item => item.run_id), ids);
    assert.equal(submissions.length, 2);
    assert.deepEqual((await items(page, "/api/runs")).filter(item => !baseline.has(item.run_id))
      .map(item => item.run_id).sort(), [...ids].sort());

    const other = await browser.newPage({ viewport: mobileSize });
    await login(other, "/assistant?chat=new", "s02");
    assert.equal((await api(other, history + "/" + id)).status(), 404);
    assert.equal((await api(other, "/api/runs/" + ids[0])).status(), 404);
    assert(!(await items(other, history)).some(item => item.conversation_id === id));
    await other.close();

    // Discard the entire browser context (tokens, in-memory receipts and draft).
    await page.context().close();
    const renewed = await browser.newPage({ viewport: mobileSize });
    renewed.on("pageerror", error => errors.push(error.message));
    await login(renewed, conversation.pathname + conversation.search);
    await cards(renewed).nth(1).getByText("已完成", { exact: true }).waitFor();
    assert.deepEqual(await cards(renewed).locator("code").allTextContents(), ids);
    assert.equal(await renewed.getByRole("region", { name: "实验方案", exact: true }).count(), 0);
    await button(cards(renewed).nth(0), "加入对比").click();
    await button(cards(renewed).nth(1), "加入对比").click();
    await button(renewed, "查看对比").click();
    const reopened = renewed.getByRole("region", { name: "实验对比", exact: true });
    await reopened.getByText("缺少有效回执或可读原图，只分别展示结果。", { exact: true }).waitFor();
    assert.equal(await reopened.getByText(/唯一改动/).count(), 0);
    await button(reopened, "关闭对比").click();
    await ask(renewed, "只降低低阈值就一定保留吗");
    await reply(renewed).getByText(/不一定。两次右半区对比讨论的是强边起点/).waitFor();
    await stop(renewed).waitFor({ state: "hidden" });
    await screenshot(renewed, "relogin-375");
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ splitMs, counted, ids, mainConversation: id, submissions: submissions.length }));
    await faults(browser);
    console.log("Browser faults: stop, reopen, upstream EOF, switch/disconnect, delete with late response");
    await lostConfirmationAndChart(browser);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
