const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { mkdir, readFile } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [base, screenshots] = process.argv.slice(2);
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
assert(process.env.QA_STUDENT && process.env.P0QA_PYTHON && screenshots);
const runs = page => page.getByRole("region", { name: "实验运行" });
const panel = page => page.getByRole("complementary", { name: "编辑实验" });
const dialog = page => page.getByRole("dialog", { name: "核对实验方案" });
const high = page => panel(page).getByRole("spinbutton", { name: "高阈值" });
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

async function rows(page) {
  const token = await page.evaluate(() => localStorage.getItem("mvstudy.access_token"));
  const response = await page.request.get(base + "/api/runs", { headers: { Authorization: "Bearer " + token } });
  assert(response.ok());
  return (await response.json()).items;
}

async function prepare(page) {
  await page.getByRole("combobox", { name: "引用案例" }).selectOption("cv-11-canny");
  await page.locator(".chat-compose").getByRole("button", { name: "准备实验" }).click();
  await high(page).waitFor();
  assert.equal(await high(page).inputValue(), "150");
}

function worker() {
  const result = spawnSync(process.env.P0QA_PYTHON,
    ["-c", "from mvstudy.domains.experiments.worker import run_forever; assert run_forever(once=True) == 1"], { timeout: 20000 });
  assert.equal(result.status, 0, "Real local CPU worker must finish one queued run");
}

async function download(page, card) {
  const [item] = await Promise.all([page.waitForEvent("download"), card.getByRole("button", { name: "下载 PNG" }).click()]);
  assert.match(item.suggestedFilename(), /^run_.*\.png$/);
  const data = await readFile(await item.path());
  assert.deepEqual([...data.subarray(0, 8)], [137, 80, 78, 71, 13, 10, 26, 10]);
  return data;
}

(async () => {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const desktop = await login(browser, 1440);
    const faults = [];
    const confirms = [];
    const recovery = [];
    desktop.on("pageerror", error => faults.push(error.message));
    desktop.on("request", req => {
      const path = new URL(req.url()).pathname;
      if (path.endsWith("/confirm")) confirms.push(path);
      else if (req.method() === "GET" && path.startsWith("/api/assistant/actions/")) recovery.push(path);
    });
    const baseline = (await rows(desktop)).length;
    await prepare(desktop);
    await panel(desktop).getByRole("button", { name: "使用课程样图" }).click();
    await panel(desktop).getByRole("img", { name: "当前实验输入预览" }).waitFor();
    await panel(desktop).getByRole("button", { name: "核对并运行" }).click();
    await dialog(desktop).getByText("课程样图.png").waitFor();
    assert.equal((await rows(desktop)).length, baseline);
    await dialog(desktop).getByRole("button", { name: "返回编辑" }).click();
    await high(desktop).fill("151");
    await panel(desktop).getByRole("button", { name: "核对并运行" }).click();
    assert.equal(await dialog(desktop).getByText("151", { exact: true }).count(), 1);
    await desktop.screenshot({ path: join(screenshots, "42-desktop-confirm.png") });
    await desktop.route("**/api/assistant/actions/*/confirm", async route => {
      const reply = await route.fetch();
      assert.equal(reply.status(), 202);
      await route.abort(); // Worker has not started; only the committed response was lost.
    }, { times: 1 });
    await dialog(desktop).getByRole("button", { name: "确认运行" }).click();
    await runs(desktop).getByText("排队中", { exact: true }).waitFor();
    assert.equal(confirms.length, 1);
    assert.deepEqual(recovery, [confirms[0].replace(/\/confirm$/, "")]);
    const conversation = desktop.url();
    const firstId = await runs(desktop).locator("code").innerText();
    await desktop.getByRole("link", { name: "新对话" }).click();
    assert.equal(await runs(desktop).count(), 0);
    worker();
    await desktop.locator(".chat-list").getByRole("link", { name: "准备实验" }).first().click();
    assert.equal(desktop.url(), conversation);
    await runs(desktop).getByText("已完成", { exact: true }).waitFor();
    assert.equal(await runs(desktop).locator("code").innerText(), firstId);
    await runs(desktop).getByRole("img").waitFor();
    const firstPng = await download(desktop, runs(desktop));
    await desktop.reload();
    await runs(desktop).getByText("已完成", { exact: true }).waitFor();
    assert.equal(await runs(desktop).locator("code").innerText(), firstId);
    assert.equal(await desktop.getByRole("region", { name: "实验方案" }).count(), 0);
    await runs(desktop).getByRole("img").waitFor();
    assert(await fit(desktop));
    await desktop.screenshot({ path: join(screenshots, "42-desktop-result.png") });

    const mobile = await login(browser, 375);
    mobile.on("pageerror", error => faults.push(error.message));
    await prepare(mobile);
    await panel(mobile).getByLabel("选择图片").setInputFiles(join("backend/mvstudy/domains/cases/course_v1/binary-segment/sample.png"));
    await panel(mobile).getByRole("img", { name: "当前实验输入预览" }).waitFor();
    await high(mobile).fill("80");
    await panel(mobile).getByRole("button", { name: "核对并运行" }).click();
    await dialog(mobile).getByText("sample.png", { exact: true }).waitFor();
    assert(await fit(mobile));
    await mobile.screenshot({ path: join(screenshots, "42-mobile-confirm-375.png") });
    await dialog(mobile).getByRole("button", { name: "确认运行" }).click();
    await runs(mobile).getByText("排队中", { exact: true }).waitFor();
    worker();
    await runs(mobile).getByText("已完成", { exact: true }).waitFor();
    assert.notEqual(await runs(mobile).locator("code").innerText(), firstId);
    await runs(mobile).getByRole("img").waitFor();
    assert(!(await download(mobile, runs(mobile))).equals(firstPng));
    await mobile.screenshot({ path: join(screenshots, "42-mobile-result-375.png") });
    await runs(mobile).getByRole("button", { name: "新建运行方案" }).click();
    await panel(mobile).getByRole("img", { name: "当前实验输入预览" }).waitFor();
    assert.equal(await high(mobile).inputValue(), "80");
    assert.equal((await rows(mobile)).length, baseline + 2);
    await high(mobile).fill("88");
    await panel(mobile).getByRole("button", { name: "核对并运行" }).click();
    await dialog(mobile).getByRole("button", { name: "确认运行" }).click();
    await runs(mobile).last().getByText("排队中", { exact: true }).waitFor();
    assert.equal(await runs(mobile).count(), 2);
    worker();
    await runs(mobile).last().getByText("已完成", { exact: true }).waitFor();
    assert.equal((await rows(mobile)).length, baseline + 3);
    const question = mobile.getByRole("textbox", { name: "问题" });
    await question.fill("调高一点会怎样");
    await question.press("Enter");
    await high(mobile).waitFor();
    assert.equal(await high(mobile).inputValue(), "88");
    await panel(mobile).getByRole("button", { name: "返回对话" }).click();
    const proposal = mobile.getByRole("region", { name: "实验方案" });
    await proposal.getByText("建议：高阈值 160", { exact: true }).waitFor();
    assert.equal(await runs(mobile).count(), 2);
    assert.equal((await rows(mobile)).length, baseline + 3);
    assert.deepEqual(faults, []);
    console.log("42: Edge 1440px/375px; explicit review, exact-key loss recovery, switch/reload, true CPU results and authenticated PNG, new action for rerun");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
