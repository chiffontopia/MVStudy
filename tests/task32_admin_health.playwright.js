async (page) => {
  await page.addInitScript(() => {
    localStorage.setItem("mvstudy.access_token", "task32-test-token");
  });
  await page.route("**/api/me", (route) => route.fulfill({
    json: {
      user_id: "test-admin", display_name: "验收管理员", role_id: "admin",
      permissions: ["admin.health"], classes: [],
    },
  }));

  const scenarios = [
    { status: 200, json: { status: "ok", services: [] }, label: "运行正常" },
    { status: 503, json: { status: "down", services: [] }, label: "服务未就绪（HTTP 503）" },
    { status: 500, json: { error: { message: "健康接口测试故障" } }, label: "状态未知" },
  ];
  for (const { status, json, label } of scenarios) {
    let releaseHome;
    const homePending = new Promise((resolve) => { releaseHome = resolve; });
    await page.route("**/api/home", async (route) => {
      await homePending;
      await route.fulfill({ status: 500, json: { error: { message: "首页指标测试故障" } } });
    });
    await page.route("**/api/admin/health", (route) => route.fulfill({ status, json }));
    try {
      await page.goto("http://127.0.0.1:5173/", { waitUntil: "domcontentloaded" });
      await page.getByText("正在加载首页数据…", { exact: true }).waitFor({ timeout: 5000 });
      await page.getByText(label, { exact: true }).waitFor({ timeout: 5000 });
    } finally {
      releaseHome();
    }
    await page.getByText("首页指标测试故障", { exact: true }).waitFor({ timeout: 5000 });
    await page.getByText(label, { exact: true }).waitFor({ timeout: 5000 });
    await page.unroute("**/api/home");
    await page.unroute("**/api/admin/health");
  }
  return "3 health states stayed visible while P1 was pending and after P1 failed";
}
