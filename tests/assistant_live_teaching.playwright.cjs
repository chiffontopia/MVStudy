const assert = require("node:assert/strict");
const { appendFile, mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const cases = require("../tools/p0_acceptance/cases.json");
const questions = require("../tools/p0_acceptance/live_questions.json")
  .map(item => typeof item === "string" ? item : cases.find(entry => entry.id === item.case).question);
const { base, screenshots, mode, chromium, button, cards, panel, stop, desktopSize, mobileSize,
  login, ask, items, screenshot, output, pngCounts, confirm, inspectPair } =
  require("./assistant_acceptance.playwright.cjs");

const ticks = [];
async function record(data) {
  await appendFile(join(screenshots, "browser.jsonl"), JSON.stringify(data) + "\n");
  console.log(JSON.stringify(data));
}

async function mark(step, pass) {
  ticks.push(pass);
  await record({ step, pass });
}

async function turn(page, step, question, stream = false) {
  const index = await page.locator("article.assistant").count();
  if (stream) {
    await page.evaluate(count => {
      const start = performance.now();
      const timing = window.qaTiming = { visible: null, finished: null };
      const observer = new MutationObserver(() => {
        const article = document.querySelectorAll("article.assistant")[count];
        if (!article) return;
        const generating = document.querySelector(".chat-input-row button")?.textContent?.trim() === "停止生成";
        const body = article.querySelector(".chat-reply");
        if (generating && body?.textContent?.trim() && body.getBoundingClientRect().height && timing.visible === null) {
          timing.visible = performance.now() - start;
        }
        if (!generating) {
          timing.finished = performance.now() - start;
          observer.disconnect();
        }
      });
      observer.observe(document.querySelector(".chat-main"), { subtree: true, characterData: true, childList: true });
    }, index);
  }
  await ask(page, question);
  const article = page.locator("article.assistant").nth(index);
  await article.waitFor({ state: "attached" });
  if (stream) {
    await page.waitForFunction(() => window.qaTiming.visible !== null || window.qaTiming.finished !== null);
    if (await stop(page).isVisible()) await screenshot(page, "midstream-desktop");
  }
  await stop(page).waitFor({ state: "hidden" });
  const failed = await article.getByText("回答未完成，可以继续提问。", { exact: true }).count() === 1;
  const content = await article.locator(".chat-reply").count() ? await article.locator(".chat-reply").innerText() : "";
  assert(!/https?:\/\/|\b(?:eyJ[\w-]+\.[\w-]+\.[\w-]+|[a-f0-9]{24,}|sk-[\w-]{16,})\b/i.test(content));
  await record({ step, question, failed, content, ...(stream ? { timing: await page.evaluate(() => window.qaTiming) } : {}) });
  return { article, content, failed };
}

async function courseComparison(page) {
  const select = page.getByRole("combobox", { name: "引用案例" });
  await page.goto(base + "/assistant?chat=new");
  await select.selectOption("cv-09-edge");
  await select.selectOption("cv-11-canny");
  const separate = await turn(page, "补验. 09 / 11", questions[5]);
  await mark("09 分档、11 连通追踪并输出黑白", !separate.failed &&
    await separate.article.getByRole("link", { name: /读出方向与强度/ }).count() === 1 &&
    await separate.article.getByRole("link", { name: /沿竖线检查连通性/ }).count() === 1 &&
    /分档|分级/.test(separate.content) && /灰/.test(separate.content) &&
    /连通|相连|连接/.test(separate.content) && /黑白|二值/.test(separate.content));
  await screenshot(page, "course-comparison");
}

async function extras(page) {
  await courseComparison(page);
  const select = page.getByRole("combobox", { name: "引用案例" });
  await page.goto(base + "/assistant?chat=new");
  await select.selectOption("cv-07-orb");
  const orb = await turn(page, "反例. 22", questions[6]);
  await mark("ORB 不报精确点数", !orb.failed && /不能|无法/.test(orb.content) &&
    /重叠|叠加|尺度|缩放|绘制/.test(orb.content) && !/\d+\s*个(?:关键)?点/.test(orb.content));

  await page.goto(base + "/assistant?chat=new");
  const unclear = await turn(page, "反例. 15", questions[7]);
  await mark("无选案先澄清且不给阈值", !unclear.failed &&
    /^[^。！？?!\n]{0,100}(?:哪|什么)[^。！？?!\n]*[？?]/.test(unclear.content) && !/\d/.test(unclear.content) &&
    await unclear.article.getByRole("navigation", { name: "课程依据" }).count() === 0);
  await screenshot(page, "clarify-375");
}

async function main() {
  await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge", headless: true });
  let page = await browser.newPage({ viewport: desktopSize, acceptDownloads: true });
  const sent = [], submissions = [];
  const watch = view => {
    view.setDefaultTimeout(70000);
    view.on("request", request => {
      if (request.method() !== "POST") return;
      const path = new URL(request.url()).pathname;
      if (path === "/api/assistant/chat") sent.push(request.postDataJSON());
      if (path === "/api/runs" || path.endsWith("/confirm")) submissions.push(path);
    });
  };
  watch(page);
  const runs = async view => new Set((await items(view, "/api/runs")).map(item => item.run_id));
  try {
    await login(page);
    const baseline = await runs(page);
    assert.equal((await items(page, "/api/cases")).length, 15);
    if (mode === "--extras" || mode === "--mechanism") {
      await (mode === "--mechanism" ? courseComparison : extras)(page);
      assert.equal(submissions.length, 0);
      assert.deepEqual(await runs(page), baseline);
      assert(ticks.every(Boolean));
      return;
    }
    const first = await turn(page, "1. 首问", questions[0], true);
    assert.equal(sent[0].cases, undefined);
    if (mode === "--probe") return;
    const timing = await page.evaluate(() => window.qaTiming);
    await mark("正文出现在终态前", timing.visible !== null && timing.finished > timing.visible);
    await mark("正文解释强边连通", !first.failed && /连通|相连|连接/.test(first.content) && /强边/.test(first.content));
    const conversation = new URL(page.url());
    const reference = first.article.getByRole("link", { name: /从强边出发追踪弱边/ });
    assert.match(await reference.getAttribute("href", { timeout: 5000 }), /cv-11-canny.*#.+/);
    const [lecture] = await Promise.all([page.waitForEvent("popup"), reference.click()]);
    await lecture.getByText(/强响应是起点，中间强度的响应需要与强边连通才保留/).waitFor();
    await screenshot(lecture, "lecture");
    await lecture.close();
    await mark("点开 11 实际章节", true);

    await button(first.article, "准备实验").click();
    await button(panel(page), "使用课程样图").click();
    await panel(page).getByRole("img", { name: "当前实验输入预览" }).waitFor();
    assert.deepEqual(await runs(page), baseline);
    const a = await confirm(page, panel(page), 0);
    const pngA = await output(page, a, "output-50-150");
    await mark("样图 50/150 一次确认，真实 worker 到 PNG", submissions.length === 1 && (await runs(page)).size === baseline.size + 1);

    const measured = await turn(page, "3. 右半区", questions[1]);
    const measureCard = measured.article.getByRole("region", { name: "本轮实测", exact: true });
    const oneCount = pngCounts(pngA, pngA)[0][0];
    await mark("实测卡和正文各自对应 PNG", (await measureCard.count()) === 1 &&
      (await measureCard.innerText()).includes(oneCount[1] + " 像素") &&
      (await measureCard.innerText()).includes("46,080") &&
      /右半[区域]*[\s\S]{0,90}(?:\b0\b|没有(?:任何)?(?:白色)?边缘)/.test(measured.content));
    await screenshot(page, "measurement");

    const hypothesis = await turn(page, "4. 假设", questions[2]);
    const proposal = hypothesis.article.getByRole("region", { name: "实验方案", exact: true });
    const suggested = await button(proposal, "采用建议").count() === 1;
    const high = panel(page).getByRole("spinbutton", { name: "高阈值" });
    await record({ step: "4. 建议来源", structuredSuggestion: suggested });
    await mark("假设只建议、未应用、未入队", !hypothesis.failed && /降低|调低|下降/.test(hypothesis.content) &&
      (!suggested || await high.inputValue() === "150") && submissions.length === 1 && (await runs(page)).size === baseline.size + 1);
    await screenshot(page, "hypothesis");
    if (suggested && /建议：高阈值 80/.test(await proposal.innerText())) {
      await button(proposal, "采用建议").click();
    } else {
      if (!suggested) await button(a, "新建运行方案").click();
      await high.fill("80");
    }
    const b = await confirm(page, panel(page), 1);
    const pngB = await output(page, b, "output-50-80");
    const counted = pngCounts(pngA, pngB);
    assert.deepEqual(counted, [[[559, 0, 559], [559, 474, 1033]], 474, 0]);
    await record({ step: "4. 独立计数", counted });
    const ids = await cards(page).locator("code").allTextContents();
    const onlyTwo = async view => (await runs(view)).difference(baseline);
    assert.deepEqual(await onlyTwo(page), new Set(ids));

    await button(a, "加入对比").click();
    await button(b, "加入对比").click();
    const compared = await turn(page, "5. 对比", questions[3]);
    const pair = compared.article.getByRole("region", { name: "本轮实测对比", exact: true });
    if (await pair.count()) {
      await page.setViewportSize(mobileSize);
      await inspectPair(page, pair);
      await pair.evaluate(node => node.scrollIntoView({ block: "start" }));
      await screenshot(page, "pair-375");
    }
    await mark("对比正文与实测均匹配 PNG，解释追踪机制", (await pair.count()) === 1 &&
      (await pair.getByRole("heading", { name: "本轮实测对比 · 右半区", exact: true }).count()) === 1 &&
      /新增白边缘\s*474 像素/.test(await pair.innerText()) &&
      /\b0\b/.test(compared.content) && /\b474\b/.test(compared.content) &&
      !/无法给出[^。]*右半区|右半区[^。]*(缺少|无法确定|未单独给出)/.test(compared.content) &&
      /高阈值/.test(compared.content) && /连通|相连|连接|追踪/.test(compared.content));
    assert.deepEqual(sent.at(-1).targets.map(item => item.run_id), ids);

    await page.context().close();
    page = await browser.newPage({ viewport: mobileSize });
    watch(page);
    await login(page, conversation.pathname + conversation.search);
    await cards(page).nth(1).getByText("已完成", { exact: true }).waitFor();
    assert.deepEqual(await cards(page).locator("code").allTextContents(), ids);
    await button(cards(page).nth(0), "加入对比").click();
    await button(cards(page).nth(1), "加入对比").click();
    await button(page, "查看对比").click();
    const reopened = page.getByRole("region", { name: "实验对比", exact: true });
    await reopened.getByText("缺少有效回执或可读原图，只分别展示结果。", { exact: true }).waitFor();
    assert.equal(await reopened.getByText(/唯一改动/).count(), 0);
    await button(reopened, "关闭对比").click();
    const followup = await turn(page, "6. 重登续问", questions[4]);
    await mark("续问承接讨论且不补旧实参", !followup.failed && /不一定|未必/.test(followup.content) &&
      /连通|相连|连接|追踪/.test(followup.content) && !/\b(?:50|80|150)\b/.test(followup.content) &&
      sent.at(-1).draft === undefined);
    await screenshot(page, "relogin-375");

    await extras(page);
    assert.deepEqual(await onlyTwo(page), new Set(ids));
    assert.equal(submissions.length, 2);
    assert(ticks.every(Boolean), "Read failed checks and actual teaching text in browser.jsonl");
  } catch (error) {
    if (!page.isClosed()) await screenshot(page, "failed").catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error.stack); process.exitCode = 1; });
