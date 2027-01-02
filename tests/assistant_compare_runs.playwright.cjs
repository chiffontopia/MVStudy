const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(process.env.QA_STUDENT && process.env.P0QA_PYTHON && screenshots);
const runs = page => page.getByRole("region", { name: "实验运行", exact: true });
const button = (view, name) => view.getByRole("button", { name, exact: true });

async function login(browser, width, height) {
  const page = await browser.newPage({ viewport: { width, height }, acceptDownloads: true });
  await page.goto(base + "/assistant?chat=new");
  await page.locator("[name=login]").fill("s01");
  await page.locator("[name=password]").fill(process.env.QA_STUDENT);
  await button(page, "登录").click();
  await page.getByRole("textbox", { name: "问题" }).waitFor();
  return page;
}

async function launch(page, caseId, fields, image) {
  const index = await runs(page).count();
  await page.getByRole("combobox", { name: "引用案例" }).selectOption(caseId);
  await button(page.locator(".chat-compose"), "准备实验").click();
  const panel = page.getByRole("complementary", { name: "编辑实验" });
  if (image) await panel.getByLabel("选择图片").setInputFiles(image);
  else await button(panel, "使用课程样图").click();
  await panel.getByRole("img", { name: "当前实验输入预览" }).waitFor();
  for (const [name, value] of Object.entries(fields)) {
    await panel.locator(`input[data-field="${name}"]`).fill(String(value));
  }
  await button(panel, "核对并运行").click();
  await button(page.getByRole("dialog", { name: "核对实验方案" }), "确认运行").click();
  const card = runs(page).nth(index);
  await card.getByText("已完成", { exact: true }).waitFor();
  await card.locator("img").waitFor();
  await button(card, "加入对比").waitFor();
  return card;
}

async function download(page, card) {
  const [file] = await Promise.all([page.waitForEvent("download"), button(card, "下载 PNG").click()]);
  return file.path();
}

function python(script, ...args) {
  const output = spawnSync(process.env.P0QA_PYTHON, ["-c", script, ...args], { encoding: "utf8" });
  assert.equal(output.status, 0, output.stderr);
  return output.stdout;
}

async function selectPair(page, first, second) {
  await button(first, "加入对比").click();
  await button(second, "加入对比").click();
  await button(page, "查看对比").click();
  const panel = page.getByRole("region", { name: "实验对比", exact: true });
  await panel.getByRole("img", { name: "B 的原始结果图" }).waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  return panel;
}

function inspect(before, after) {
  return JSON.parse(python(`
from collections import Counter
from PIL import Image
import json, sys
with Image.open(sys.argv[1]) as a, Image.open(sys.argv[2]) as b:
    w, h = a.size
    print(json.dumps({
        "halves": [[Counter(im.crop((x, 0, y, h)).getdata())[255]
                    for x, y in [(0, w//2), (w//2, w), (0, w)]]
                   for im in (a, b)],
        "histograms": [Counter(im.getdata()) for im in (a, b)],
        "added": sum(x == 0 and y == 255 for x, y in zip(a.getdata(), b.getdata())),
        "removed": sum(x == 255 and y == 0 for x, y in zip(a.getdata(), b.getdata())),
        "changed": sum(x != y for x, y in zip(a.getdata(), b.getdata())),
    }))
`, before, after));
}

(async () => {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await login(browser, 1440, 950);
    const errors = [], sent = [], submitted = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (path === "/api/assistant/chat") sent.push(request.postDataJSON());
      if (/^\/api\/(?:assistant\/actions|runs)/.test(path) && request.method() === "POST") submitted.push(path);
    });
    const a = await launch(page, "cv-11-canny", { low: 50, high: 150 });
    const b = await launch(page, "cv-11-canny", { low: 50, high: 80 });
    const expected = inspect(await download(page, a), await download(page, b));
    const [before, after] = expected.halves;
    assert.deepEqual(before, [559, 0, 559]);
    assert(after[1] > 0);
    assert.equal(after[0] + after[1], after[2]);
    assert.equal(expected.added - expected.removed, after[2] - before[2]);
    const submits = submitted.length;
    const panel = await selectPair(page, a, b);
    await panel.getByText("唯一改动：高阈值 150 → 80", { exact: true }).waitFor();
    assert.match(await panel.innerText(), new RegExp(`新增白边缘\\s*${expected.added} 像素`));
    const cards = panel.locator(".pair article");
    assert.equal(await cards.count(), 2);
    assert((await cards.nth(0).boundingBox()).x < (await cards.nth(1).boundingBox()).x);
    await panel.screenshot({ path: join(screenshots, "44-canny-pair-desktop.png") });

    await panel.getByRole("combobox", { name: "对比区域" }).selectOption("right");
    await panel.getByText("x [192, 384) · y [0, 240) · 192 × 240 像素", { exact: true }).first().waitFor();
    assert.match(await panel.innerText(), new RegExp(`新增白边缘\\s*${after[1]} 像素`));
    await button(panel, "交换 A / B").click();
    await panel.getByText("唯一改动：高阈值 80 → 150", { exact: true }).waitFor();
    assert.match(await panel.innerText(), new RegExp(`消失白边缘\\s*${after[1]} 像素`));
    await button(panel, "交换 A / B").click();
    await panel.getByText("唯一改动：高阈值 150 → 80", { exact: true }).waitFor();
    await button(panel, "关闭对比").click();

    const question = page.getByRole("textbox", { name: "问题" });
    await question.fill("对比这两次右半区，那里难道有 999 个白边缘像素？");
    await question.press("Enter");
    const evidence = page.getByRole("region", { name: "本轮实测对比", exact: true });
    await evidence.getByRole("img", { name: "B 的原始结果图" }).waitFor();
    await evidence.getByRole("heading", { name: "本轮实测对比 · 右半区", exact: true }).waitFor();
    await page.getByText(`以实测为准：A 有 0 个白边缘像素，B 有 ${after[1]} 个。`, { exact: false }).waitFor();
    await page.getByRole("link", { name: /从强边出发追踪弱边/ }).waitFor();
    assert.deepEqual(sent.at(-1).targets.map(({ run_id }) => run_id), [await a.locator("code").innerText(), await b.locator("code").innerText()]);
    assert.equal(submitted.length, submits, "compare must not submit or prepare a new run");
    await evidence.screenshot({ path: join(screenshots, "44-canny-pair-answered.png") });

    const mobile = await login(browser, 375, 812);
    mobile.on("pageerror", e => errors.push(e.message));
    const image = join(require("node:os").tmpdir(), `mvstudy-44-equalize-${process.pid}.png`);
    python("from PIL import Image; import sys; im=Image.new('L',(80,80)); im.putdata([100]*3200+[128]*3200); im.save(sys.argv[1])", image);
    let original, equalized;
    try {
      original = await launch(mobile, "cv-10-equalize", { strength: 0 }, image);
      equalized = await launch(mobile, "cv-10-equalize", { strength: 100 }, image);
    } finally {
      await require("node:fs/promises").rm(image, { force: true });
    }
    const gray = inspect(await download(mobile, original), await download(mobile, equalized));
    assert.deepEqual(gray.histograms, [{ 100: 3200, 128: 3200 }, { 0: 3200, 255: 3200 }]);
    assert.equal(gray.changed, 6400);
    const grayPanel = await selectPair(mobile, original, equalized);
    assert.match(await grayPanel.innerText(), /灰度变化位置\s*6,400 像素/);
    assert.doesNotMatch(await grayPanel.innerText(), /前景/);
    assert.equal(await grayPanel.getByRole("img", { name: /输出灰度直方图/ }).count(), 2);
    await grayPanel.locator(".pair img").first().scrollIntoViewIfNeeded();
    await mobile.screenshot({ path: join(screenshots, "44-equalize-pair-375.png") });
    const outputPlots = grayPanel.locator("figure").filter({ hasText: "输出灰度直方图" });
    await outputPlots.nth(1).locator("summary").click();
    await outputPlots.nth(1).getByText("灰度 255：3,200 像素", { exact: true }).waitFor();
    await outputPlots.nth(0).locator("summary").click();
    await outputPlots.nth(0).getByText("灰度 100：3,200 像素", { exact: true }).waitFor();
    await outputPlots.nth(1).scrollIntoViewIfNeeded();
    await mobile.screenshot({ path: join(screenshots, "44-equalize-histograms-375.png") });
    await mobile.reload();
    const degraded = await selectPair(mobile, runs(mobile).nth(0), runs(mobile).nth(1));
    await degraded.getByText("缺少有效回执或可读原图，只分别展示结果。", { exact: true }).waitFor();
    assert.equal(await degraded.getByRole("img", { name: /输出灰度直方图/ }).count(), 2);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ canny: expected, equalization: gray, desktop: 1440, mobile: 375 }));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
