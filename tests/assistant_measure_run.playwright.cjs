const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(process.env.QA_STUDENT && process.env.P0QA_PYTHON && screenshots);
const runs = page => page.getByRole("region", { name: "实验运行" });
const panel = page => page.getByRole("complementary", { name: "编辑实验" });
const dialog = page => page.getByRole("dialog", { name: "核对实验方案" });
const fit = page => page.evaluate(() => document.documentElement.scrollWidth === innerWidth);

async function login(browser, width) {
  const page = await browser.newPage({ viewport: { width, height: width === 375 ? 812 : 950 }, acceptDownloads: true });
  await page.goto(base + "/assistant?chat=new");
  await page.locator("[name=login]").fill("s01");
  await page.locator("[name=password]").fill(process.env.QA_STUDENT);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.getByRole("textbox", { name: "问题" }).waitFor();
  return page;
}

async function launch(page, caseId, custom) {
  await page.getByRole("combobox", { name: "引用案例" }).selectOption(caseId);
  await page.locator(".chat-compose").getByRole("button", { name: "准备实验" }).click();
  if (custom) await panel(page).getByLabel("选择图片").setInputFiles(custom);
  else await panel(page).getByRole("button", { name: "使用课程样图" }).click();
  await panel(page).getByRole("img", { name: "当前实验输入预览" }).waitFor();
  await panel(page).getByRole("button", { name: "核对并运行" }).click();
  await dialog(page).getByRole("button", { name: "确认运行" }).click();
  const card = runs(page);
  await card.getByText("已完成", { exact: true }).waitFor();
  await card.locator("img").waitFor();
  await card.getByRole("region", { name: "基础统计" }).waitFor();
  assert(await fit(page));
  return card;
}

async function outputInk(page, card) {
  const [item] = await Promise.all([page.waitForEvent("download"), card.getByRole("button", { name: "下载 PNG" }).click()]);
  const path = await item.path();
  const counted = spawnSync(process.env.P0QA_PYTHON, ["-c", [
    "from PIL import Image", "from collections import Counter", "import json,sys",
    "im = Image.open(sys.argv[1])",
    "regions = [im.crop((0,0,im.width//2,im.height)), im.crop((im.width//2,0,im.width,im.height)), im]",
    "print(json.dumps([Counter(area.getdata()) for area in regions]))",
  ].join("\n"), path]);
  assert.equal(counted.status, 0);
  return JSON.parse(counted.stdout);
}

(async () => {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await login(browser, 1440);
    const chatBodies = [], errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("request", request => {
      if (new URL(request.url()).pathname === "/api/assistant/chat") chatBodies.push(request.postDataJSON());
    });
    const card = await launch(page, "cv-11-canny");
    assert.equal(chatBodies.length, 1, "statistics must not send a model turn");
    const [left, right, total] = await outputInk(page, card);
    assert.deepEqual([left[255] || 0, right[255] || 0, total[255] || 0], [559, 0, 559]);
    assert.match(await card.innerText(), /白边缘\s*559 像素/);
    assert.match(await card.innerText(), /分母：92,160 个区域像素/);
    await card.screenshot({ path: join(screenshots, "43-canny-desktop.png") });

    const question = page.getByRole("textbox", { name: "问题" });
    await question.fill("右半区有多少边缘像素？");
    await question.press("Enter");
    const measured = page.getByRole("region", { name: "本轮实测" });
    await measured.getByText("0 像素", { exact: true }).waitFor();
    await page.getByText("所查区域有 0 个白边缘像素。", { exact: false }).waitFor();
    await page.getByRole("navigation", { name: "课程依据" }).waitFor();
    assert.match(await measured.innerText(), /x \[192, 384\) · y \[0, 240\)/);
    assert.match(await measured.innerText(), /分母：46,080 个区域像素/);
    await measured.locator("..").screenshot({ path: join(screenshots, "43-canny-followup-desktop.png") });
    assert.equal(chatBodies.length, 2);
    assert.equal(chatBodies[1].targets.length, 1);

    const mobile = await login(browser, 375);
    mobile.on("pageerror", e => errors.push(e.message));
    const image = join(screenshots, "43-fixture-equalize.png");
    const fixture = spawnSync(process.env.P0QA_PYTHON, ["-c", "from PIL import Image; import sys; im=Image.new('L',(80,80)); im.putdata([100]*3200+[128]*3200); im.save(sys.argv[1])", image]);
    assert.equal(fixture.status, 0);
    const equal = await launch(mobile, "cv-10-equalize", image);
    assert.deepEqual((await outputInk(mobile, equal))[2], { "0": 3200, "255": 3200 });
    await equal.getByRole("img", { name: /输出灰度直方图/ }).waitFor();
    assert.match(await equal.innerText(), /有效灰度级\s*2 级/);
    assert.match(await equal.innerText(), /灰度改变\s*6,400 像素/);
    await equal.getByRole("img", { name: /输出灰度直方图/ }).scrollIntoViewIfNeeded();
    await mobile.screenshot({ path: join(screenshots, "43-equalize-mobile-375.png") });
    await mobile.reload();
    const recovered = runs(mobile).getByRole("region", { name: "基础统计" });
    await recovered.getByText("仅统计结果图", { exact: false }).waitFor();
    assert.equal(await recovered.getByRole("img", { name: /输入灰度直方图/ }).count(), 0);
    assert.equal(await recovered.getByRole("img", { name: /输出灰度直方图/ }).count(), 1);
    assert(await fit(mobile));
    assert.deepEqual(errors, []);
    console.log("43: 1440px Canny 559 / 0 / 559 and real right-half follow-up; 375px equalize 3200×2, chart and no-receipt reload");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
