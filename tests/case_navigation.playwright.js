async (page) => {
  await page.addInitScript(() => localStorage.setItem("mvstudy.access_token", "case-test-token"));
  const lesson = { case_id: "canny", version: 2, title: "Canny", category: "边缘", level: "进阶" };
  const detail = {
    ...lesson, can_publish: true, current_version: 2, description: "阈值比较", materials: [],
    algorithms: [{ algorithm_id: "canny", algorithm_version: "1" }],
  };
  await page.route("**/api/me", route => route.fulfill({ json: {
    user_id: "u1", display_name: "维护员", role_id: "editor", classes: [], permissions: ["case.read", "case.write"],
  } }));
  await page.route("**/api/cases*", route => route.fulfill({ json: { items: [lesson] } }));
  await page.route("**/api/cases/canny/versions/2", route => route.fulfill({ json: detail }));
  await page.route("**/api/algorithms?*", route => route.fulfill({ json: { items: [] } }));

  const list = new URL("http://127.0.0.1:5173/cases?q=Canny&category=边缘&level=进阶");
  await page.goto(list.href);
  await page.getByRole("link", { name: "Canny" }).click();
  await page.getByRole("button", { name: "编辑案例" }).click();
  await page.getByRole("button", { name: "取消" }).click();
  await page.getByRole("link", { name: "启动实验" }).click();
  await page.getByRole("heading", { name: "在线实验" }).waitFor();
  await page.reload();
  await page.getByRole("link", { name: /返回案例详情/ }).click();
  await page.getByRole("link", { name: "返回列表" }).click();
  await page.getByRole("link", { name: "Canny" }).waitFor();
  if (page.url() !== list.href) throw new Error("返回列表未保留原筛选条件");
}
