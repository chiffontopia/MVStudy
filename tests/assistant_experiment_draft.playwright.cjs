const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(process.env.QA_STUDENT && screenshots, "Set QA_STUDENT and pass a screenshot directory");

async function login(browser, width) {
  const page = await browser.newPage({ viewport: { width, height: width === 375 ? 812 : 950 } });
  await page.goto(base + "/assistant?chat=new");
  await page.locator("[name=login]").fill("s01");
  await page.locator("[name=password]").fill(process.env.QA_STUDENT);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.getByRole("textbox", { name: "问题" }).waitFor();
  return page;
}

async function send(page, message) {
  const question = page.getByRole("textbox", { name: "问题" });
  await question.fill(message);
  await question.press("Enter");
}

async function recommend(page) {
  await send(page, "同样暗的两条边为什么只留一条？");
  const citation = page.getByRole("navigation", { name: "课程依据" });
  await citation.getByRole("link", { name: /主案例.*从强边出发追踪弱边/ }).waitFor();
  return citation;
}

const card = page => page.getByRole("region", { name: "实验方案" });
const panel = page => page.getByRole("complementary", { name: "编辑实验" });
const high = page => panel(page).getByRole("spinbutton", { name: "高阈值" });
const image = page => panel(page).getByLabel(/选择图片|替换图片/);
const fit = page => page.evaluate(() => document.documentElement.scrollWidth === innerWidth);

(async () => {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const desktop = await login(browser, 1440);
    const faults = [];
    const posts = [];
    desktop.on("pageerror", error => faults.push(error.message));
    desktop.on("request", request => { if (request.method() === "POST") posts.push(new URL(request.url()).pathname); });
    const cite = await recommend(desktop);
    await cite.getByRole("button", { name: "准备实验" }).click();
    await high(desktop).waitFor();
    assert.equal(await high(desktop).inputValue(), "150");
    assert.equal(await card(desktop).count(), 1);
    await panel(desktop).getByRole("button", { name: "使用课程样图" }).click();
    await panel(desktop).getByRole("img", { name: "当前实验输入预览" }).waitFor();
    assert.equal(await posts.filter(path => path === "/api/assistant/experiment-inputs").length, 1);
    await high(desktop).fill("40");
    await panel(desktop).getByRole("alert").getByText("高阈值必须大于低阈值。").waitFor();
    await high(desktop).fill("120");
    await card(desktop).getByText("120", { exact: true }).waitFor();
    assert.deepEqual(posts, ["/api/assistant/chat", "/api/assistant/chat", "/api/assistant/experiment-inputs"]);
    await send(desktop, "调高一点会怎样");
    await card(desktop).getByRole("button", { name: "采用建议" }).waitFor();
    assert.equal(await high(desktop).inputValue(), "120");
    await send(desktop, "改为 80");
    await card(desktop).getByText("80", { exact: true }).waitFor();
    assert.equal(await high(desktop).inputValue(), "80");
    assert(await fit(desktop));
    await desktop.screenshot({ path: join(screenshots, "41-desktop-sample.png") });

    await image(desktop).setInputFiles(join("backend/mvstudy/domains/cases/course_v1/binary-segment/sample.png"));
    await panel(desktop).getByText("sample.png", { exact: true }).waitFor();
    await image(desktop).setInputFiles({ name: "damaged.png", mimeType: "image/png", buffer: Buffer.from("not a png") });
    await panel(desktop).getByRole("alert").getByText(/可读取的 PNG 或 JPEG/).waitFor();
    await panel(desktop).getByText("sample.png", { exact: true }).waitFor();
    const token = await desktop.evaluate(() => localStorage.getItem("mvstudy.access_token"));
    const runs = await desktop.request.get(base + "/api/runs", { headers: { Authorization: "Bearer " + token } });
    assert.deepEqual((await runs.json()).items, []);
    assert(!posts.some(path => path.includes("/runs") || path.includes("/actions")));
    await panel(desktop).getByRole("button", { name: "返回对话" }).click();
    for (const [caseId, role, label, value] of [
      ["cv-04-binary-segment", "checkbox", "反转前景与背景", false],
      ["cv-08-morphology", "combobox", "形态学操作", "open"],
    ]) {
      await desktop.getByRole("combobox", { name: "引用案例" }).selectOption(caseId);
      await desktop.locator(".chat-compose").getByRole("button", { name: "准备实验" }).click();
      const control = panel(desktop).getByRole(role, { name: label });
      await control.waitFor();
      if (role === "checkbox") assert.equal(await control.isChecked(), value);
      else assert.equal(await control.inputValue(), value);
      await panel(desktop).getByRole("button", { name: "返回对话" }).click();
    }
    assert.equal(await card(desktop).count(), 3);
    assert.equal(new Set(await card(desktop).getByRole("button", { name: "编辑方案" }).evaluateAll(buttons => buttons.map(button => button.id))).size, 3);

    const mobile = await login(browser, 375);
    mobile.on("pageerror", error => faults.push(error.message));
    await recommend(mobile);
    await send(mobile, "准备这个实验");
    await high(mobile).waitFor();
    assert.equal(await mobile.getByRole("log", { name: "对话消息" }).count(), 0);
    assert.equal(await mobile.getByRole("complementary", { name: "会话历史" }).count(), 0);
    assert(await fit(mobile));
    await mobile.screenshot({ path: join(screenshots, "41-mobile-panel-375.png") });
    await panel(mobile).getByRole("button", { name: "返回对话" }).click();
    await card(mobile).getByRole("button", { name: "编辑方案" }).waitFor();
    assert(await card(mobile).getByRole("button", { name: "编辑方案" }).evaluate(element => element === document.activeElement));
    await mobile.screenshot({ path: join(screenshots, "41-mobile-card-375.png") });
    await mobile.reload();
    await mobile.getByText("弱边能连到强边才会保留。").waitFor();
    assert.equal(await card(mobile).count(), 0);
    assert.equal(await mobile.locator("article.assistant:visible").count(), 1);
    assert.deepEqual(faults, []);
    console.log("41: desktop and 375px; real Canny/C1/F1, JPEG/PNG validation via Flask, 04/08 controls, independent card anchors, no runs");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
