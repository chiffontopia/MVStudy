const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(process.env.QA_STUDENT && screenshots, "Set QA_STUDENT and pass the screenshot directory");

(async () => {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(base + "/assistant?chat=new");
    await page.locator("[name=login]").fill("s01");
    await page.locator("[name=password]").fill(process.env.QA_STUDENT);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    const input = page.getByRole("textbox", { name: "问题" });
    await input.fill("哪两课用了双阈值，哪里能运行？");
    await input.press("Enter");

    const progress = page.getByRole("list", { name: "查证进度" });
    await progress.getByText("查询算法 · 2 项完成").waitFor();
    const answer = page.getByText(/第 9 课把双阈值之间的边缘分为灰色/);
    assert.equal(await answer.count(), 0);
    await page.screenshot({ path: join(screenshots, "40-progress-375.png") });
    await answer.waitFor();
    assert.deepEqual(await progress.getByRole("listitem").allTextContents(),
      ["查找案例 · 完成", "读取讲义 · 完成", "查询算法 · 2 项完成"]);
    assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));

    const citations = page.getByRole("navigation", { name: "课程依据" });
    const main = citations.getByRole("link", { name: /主案例.*从强边出发追踪弱边/ });
    const support = citations.getByRole("link", { name: /辅助案例.*将差值分成三档/ });
    await main.waitFor();
    await support.waitFor();
    await page.screenshot({ path: join(screenshots, "40-answer-375.png") });
    const popup = page.waitForEvent("popup");
    await main.focus();
    await main.press("Enter");
    const lesson = await popup;
    await lesson.getByRole("heading", { name: "从强边出发追踪弱边" }).waitFor();
    await lesson.getByRole("link", { name: "启动实验" }).waitFor();
    assert.equal(new URL(lesson.url()).pathname, "/cases/cv-11-canny/versions/1");
    assert.deepEqual(errors, []);
    console.log("40: tool progress appeared before text; both course citations and Canny's experiment entry are available at 375px");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
