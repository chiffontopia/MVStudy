async (page) => {
  await page.addInitScript(() => localStorage.setItem("mvstudy.access_token", "teacher-test-token"));
  const id = "a-lesson";
  const task = {
    assignment_id: id, class_id: "c1", case_id: "lab", version: 1, kind: "homework",
    title: "阈值实验", instructions: "上传源码。", due_at: "2038-01-01T06:00:00Z",
    allow_late: false, allow_resubmit_after_grade: true, can_edit: true,
  };
  let published, patch, score, revision = 1;
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.slice(4);
    switch (path) {
      case "/me":
        return route.fulfill({ json: {
          user_id: "t1", display_name: "任课老师", role_id: "teacher",
          classes: [{ class_id: "c1", relation: "teacher" }], permissions: ["grade.write", "case.read"],
        } });
      case "/cases":
        return route.fulfill({ json: { items: [{ case_id: "lab", version: 2, title: "边缘检测" }] } });
      case "/cases/lab/versions/1":
      case "/cases/lab/versions/2":
        return route.fulfill({ json: { materials: [] } });
      case "/assignments":
        if (request.method() === "POST") {
          published = request.postDataJSON();
          return route.fulfill({ status: 201, json: { assignment_id: id, recipient_count: 2 } });
        }
        if (url.searchParams.get("scope") !== "teaching") throw new Error("未读取任教班级的任务");
        return route.fulfill({ json: { items: published ? [task] : [] } });
      case `/assignments/${id}`:
        if (request.method() === "PATCH") {
          patch = request.postDataJSON();
          Object.assign(task, patch);
        }
        return route.fulfill({ json: task });
      case `/assignments/${id}/gradebook`:
        return route.fulfill({ json: { items: [
          { student_id: "u-s1", submission_id: "s" + revision, revision,
            status: score === undefined ? "pending" : "graded", score: score ?? null, comment: null },
          { student_id: "u-s2", submission_id: null, revision: null, status: "missing", score: null, comment: null },
        ] } });
      case "/classes/c1/members":
        return route.fulfill({ json: { items: [{ user_id: "u-s1", display_name: "李同学" }] } });
      case "/submissions/s1":
      case "/submissions/s2":
        return route.fulfill({ json: {
          submission_id: "s" + revision, revision, submitted_at: "2026-12-28T01:00:00Z", note: "",
          files: [{ file_id: "f1", name: "sample.py", kind: "code", encoding: "utf-8", byte_size: 14 }],
        } });
      case "/submissions/s1/grade":
        revision = 2;
        return route.fulfill({ status: 409, json: { error: { code: "stale_submission", message: "已有新版本" } } });
      case "/submissions/s2/grade":
        score = request.postDataJSON().score;
        return route.fulfill({ json: { submission_id: "s2", status: "graded", score, comment: "" } });
      default:
        throw new Error("意外的 API 请求：" + path);
    }
  });

  await page.goto("http://127.0.0.1:5173/teacher/assignments");
  await page.getByRole("link", { name: "发布新任务" }).click();
  await page.getByLabel("课程案例").selectOption("lab");
  await page.getByLabel("案例版本").fill("1");
  await page.getByLabel("任务标题").fill("阈值实验");
  await page.getByLabel("任务要求").fill("上传源码。");
  await page.getByLabel("截止时间（本地时间）").fill("2038-01-01T14:00");
  await page.getByRole("button", { name: "发布任务", exact: true }).click();
  await page.getByText("任务已发布，2 人应交。").waitFor();
  if (published.version !== 1 || published.class_id !== "c1" || published.allow_late !== false) {
    throw new Error("发布内容没有固定所选班级、案例版本和默认提交规则");
  }
  await page.getByRole("button", { name: "修改任务" }).click();
  await page.getByLabel("允许截止后补交").check();
  await page.getByLabel("允许批改后重交").uncheck();
  await page.getByRole("button", { name: "保存修改" }).click();
  await page.getByText("任务设置已保存。").waitFor();
  if (!patch.allow_late || patch.allow_resubmit_after_grade || "version" in patch || "due_at" in patch) {
    throw new Error("修改任务泄漏不可变字段，或者覆写未更改的截止时间");
  }

  await page.getByRole("button", { name: "查看 李同学 的提交" }).click();
  const href = await page.getByRole("link", { name: "评审 sample.py" }).getAttribute("href");
  if (!href.includes("submission_id=s1") || !href.includes("file_id=f1")) throw new Error("评审目标不是选中的提交");
  await page.getByLabel("分数（0–100）").fill("78");
  await page.getByRole("button", { name: "保存成绩" }).click();
  await page.getByText("学生已提交新版本，原评分未保存。请重新选择并查看最新提交。").waitFor();
  await page.getByRole("button", { name: "保存成绩" }).waitFor({ state: "hidden" });
  await page.getByRole("cell", { name: "待批 · 第 2 版" }).waitFor();
  await page.getByRole("button", { name: "查看 李同学 的提交" }).click();
  const field = page.getByLabel("分数（0–100）");
  if (await field.inputValue() !== "") throw new Error("上一版分数不应带入新版");
  await field.fill("0");
  await page.getByRole("button", { name: "保存成绩" }).click();
  await page.getByRole("cell", { name: "0 分", exact: true }).waitFor();
  if (score !== 0) throw new Error("零分未保存");
  return "发布固定版本、修改规则、选择评审目标、409 后重新选择、保存零分均通过";
}
