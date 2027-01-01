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
    await input.fill("同样暗的两条边为什么只留一条？");
    const sent = page.waitForRequest(request => request.method() === "POST" && request.url().endsWith("/api/assistant/chat"));
    await input.press("Enter");
    assert.equal((await sent).postDataJSON().cases, undefined);
    const recommendation = page.getByRole("link", { name: /主案例.*从强边出发追踪弱边.*相连与孤立弱边/ });
    await recommendation.scrollIntoViewIfNeeded();
    assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
    assert(await recommendation.evaluate(element => element.getBoundingClientRect().right <= innerWidth));
    await page.screenshot({ path: join(screenshots, "39-recommendation-375.png") });
    await recommendation.focus();
    const opened = page.waitForEvent("popup");
    await recommendation.press("Enter");
    const popup = await opened;
    const heading = popup.getByRole("heading", { name: "从强边出发追踪弱边" });
    await heading.waitFor();
    await popup.waitForFunction(() => document.activeElement?.id === location.hash.slice(1));
    assert.equal(new URL(popup.url()).pathname, "/cases/cv-11-canny/versions/1");
    assert.equal(await heading.getAttribute("id"), new URL(popup.url()).hash.slice(1));
    await popup.screenshot({ path: join(screenshots, "39-lesson-375.png") });
    assert.deepEqual(errors, []);
    console.log("39: unselected colloquial question led to a reasoned recommendation and focused C1 evidence at 375px");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
