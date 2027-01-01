"""Ticket 33: exercise the seeded loopback deployment, or re-read a saved receipt."""

import argparse
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy.stack import read_accounts

# Public development fixtures from platform.seed; never use these for a real deployment.
ACCOUNTS = {
    "admin": ("a01", "Admin@123"),
    "teacher": ("t01", "Teach@123"),
    "student": ("s01", "Stud@123"),
    "other": ("s05", "Stud@123"),
}
CASE = {"case_id": "cv-11-canny", "version": 1}
CASE_PATH = "/cases/cv-11-canny/versions/1"
PNG = b"\x89PNG\r\n\x1a\n"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def path_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", value), "无效对象编号")
    return value


def client(base, accounts=ACCOUNTS):
    # The fixture credentials must never go through a proxy or to a redirect target.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    tokens = {}

    def call(path, role=None, *, method="GET", data=None, status=200, raw=False):
        full_path = "/" if path == "/" else "/api" + path
        headers = {"Authorization": f"Bearer {tokens[role]}"} if role else {}
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        elif data is not None:
            data, content_type = data
            headers["Content-Type"] = content_type
        req = Request(base + full_path, data=data, headers=headers, method=method)
        where = f"{method} {full_path} ({role or 'anonymous'})"
        try:
            with opener.open(req, timeout=15) as response:
                actual, body = response.status, response.read()
        except HTTPError as error:
            with error:
                actual, body = error.code, error.read()
        except URLError as error:
            raise ValueError(f"{where} 连接失败：{error.reason}") from None
        if actual != status:
            try:
                code = json.loads(body)["error"]["code"]
            except (ValueError, KeyError, TypeError, UnicodeError):
                code = "无 API 错误编号"
            raise ValueError(f"{where} HTTP {actual} ({code})，预期 {status}")
        if raw or status >= 400:
            return body if raw else None
        try:
            return json.loads(body)
        except (ValueError, UnicodeError):
            raise ValueError(f"{where} 未返回 JSON") from None

    require(b'id="app"' in call("/", raw=True), "Vue 网关没有返回应用页面")
    require(call("/health").get("status") == "ok", "匿名健康探针未就绪")
    for actor, (login, password) in accounts.items():
        tokens[actor] = call("/login", method="POST", data={"login": login, "password": password})["access_token"]
        role = "student" if actor == "other" else actor
        require(call("/me", actor)["role_id"] == role, f"{actor} 登录角色不符")
        require(call("/home", actor)["role_id"] == role, f"{actor} 首页角色不符")
    call("/admin/health", "student", status=403)
    health = poll(lambda: call("/admin/health", "admin"), lambda h: h["status"] != "degraded", "worker 就绪")
    require(
        health["status"] == "ok" and {x["name"]: x["status"] for x in health["services"]} == {
            "database": "ok", "runner": "ok",
        },
        "管理员主页未报告数据库与 worker 均正常",
    )
    print("网关与三种身份：首页、健康探针、worker 就绪")
    return call


def poll(read, done, label, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = read()
        if done(result):
            return result
        time.sleep(0.5)
    raise ValueError(f"{label} 超时")


def upload(call, name, media, content):
    boundary = uuid4().hex
    head = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
        f"Content-Type: {media}\r\n\r\n"
    ).encode()
    payload = head + content + f"\r\n--{boundary}--\r\n".encode()
    return path_id(call("/files", "student", method="POST", status=201, data=(
        payload, f"multipart/form-data; boundary={boundary}",
    ))["file_id"])


def turn(call, role, intent, message, **fields):
    response = call("/assistant/turns", role, method="POST", data={"message": message, "intent": intent, **fields})
    expected = "submitted" if intent == "run" else "completed"
    require(response["intent"] == intent and response["state"] == expected, f"G1 {intent} 未进入 {expected}")
    return response["result"]


def read_records(call, refs):
    assignment_path = "/assignments/" + path_id(refs["assignment_id"])
    submission_path = "/submissions/" + path_id(refs["submission_id"])
    review_path = "/reviews/" + path_id(refs["review_id"])
    run_path = "/runs/" + path_id(refs["run_id"])
    file_path = submission_path + "/files/" + path_id(refs["attachment_id"])
    artifact_path = "/files/" + path_id(refs["artifact_id"])
    for path in (assignment_path, submission_path, file_path, run_path, artifact_path, review_path):
        call(path, "other", status=404)
    call(review_path, "student", status=404)

    attachment = call(file_path, "student", raw=True)
    require(call(file_path, "teacher", raw=True) == attachment, "师生读取的提交附件不一致")
    return {
        "assignment": call(assignment_path, "student"),
        "submission": call(submission_path, "student"),
        "attachment_b64": base64.b64encode(attachment).decode("ascii"),
        "grade": call(submission_path + "/grade", "student"),
        "review": call(review_path, "teacher"),
        "run": call(run_path, "student"),
        "artifact_b64": base64.b64encode(call(artifact_path, "student", raw=True)).decode("ascii"),
    }


def exercise(call, accounts=ACCOUNTS):
    started = datetime.now(timezone.utc)
    cases = call("/cases?limit=50", "student")["items"]
    course = [c for c in cases if c["case_id"].startswith("cv-")]
    require(len(course) == 15, "未发现 15 个课程案例")
    for case in course:
        if case["version"] != 1:
            call("/cases/" + path_id(case["case_id"]) + "/versions/1", "student")
    detail = call(CASE_PATH, "student")
    materials = detail["materials"]
    require(len(materials) == 4 and all(m["visibility"] == "course" for m in materials), "Canny 学生材料范围不符")
    answers = [m for m in call(CASE_PATH, "teacher")["materials"] if m["kind"] == "answer"]
    require(len(answers) == 1, "教师缺少参考答案")
    call(CASE_PATH + "/materials/" + path_id(answers[0]["material_id"]), "student", status=404)
    answer = turn(call, "student", "question", "Canny 双阈值：中间强度的响应为什么要与强边连通？", class_id="c1", **CASE)
    citations = answer["citations"]
    require(answer["status"] == "answered" and bool(citations), "Canny 问答没有提供引用")
    visible = {m["material_id"] for m in materials}
    for cite in citations:
        identifier = path_id(cite["material_id"])
        require(identifier in visible and bool(cite["locator"]), "问答引用不属于当前可见课程版本")
        require(call(CASE_PATH + "/materials/" + identifier, "student")["available"], "问答引用的原文不可读")
    print(f"C1/Q1：15 个案例，Canny 问答有 {len(citations)} 条可打开的引用（{answer['retriever']}）")

    dataset_id = path_id(next(m["material_id"] for m in materials if m["kind"] == "dataset"))
    dataset = call(CASE_PATH + "/materials/" + dataset_id, "student")
    sample = base64.b64decode(dataset["png_base64"], validate=True)
    require(dataset["available"] and sample.startswith(PNG), "Canny 样图不可读")
    require(any(
        a["algorithm_id"] == "canny" and a["algorithm_version"] == "1"
        for a in call("/algorithms?" + urlencode(CASE), "student")["items"]
    ), "Canny/1 未部署")
    image_id = upload(call, "canny-sample.png", "image/png", sample)
    job = turn(call, "student", "run", "运行 Canny 边缘检测", class_id="c1", **CASE,
               algorithm_id="canny", algorithm_version="1", input_file_id=image_id, params={"low": 50, "high": 150})
    run_id = path_id(job["run_id"])
    run = poll(lambda: call("/runs/" + run_id, "student"),
               lambda r: r["status"] not in ("queued", "running"), "Canny 实验")
    require(run["status"] == "succeeded" and len(run["outputs"]) == 1, f"Canny 实验 {run_id} 未完成：{run.get('error')}")
    artifact_id = path_id(run["outputs"][0]["file_id"])
    artifact = call("/files/" + artifact_id, "student", raw=True)
    require(artifact.startswith(PNG) and sample[16:24] == artifact[16:24] and sample != artifact, "Canny 产物不符")
    print(f"A1–A3/F1：{run_id} 运行成功，产物 {artifact_id}，{len(artifact)} 字节")

    assignment = call("/assignments", "teacher", method="POST", status=201, data={
        **CASE, "class_id": "c1", "kind": "experiment", "title": "33号隔离演练：Canny 实验",
        "instructions": "提交示例 Python 源文件。", "due_at": (started + timedelta(days=2)).isoformat(),
    })
    assignment_id = path_id(assignment["assignment_id"])
    require(assignment["recipient_count"] == 4, "发布时应交名单不符")
    assignment_path = "/assignments/" + assignment_id
    require(call(assignment_path, "student")["assignment_id"] == assignment_id, "学生没有收到任务")
    code = b"print(edge_count)\n"
    attachment_id = upload(call, "solution.py", "text/x-python", code)
    submission = call(assignment_path + "/submissions", "student", method="POST", status=201, data={
        "files": [{"file_id": attachment_id, "kind": "code"}], "note": "33 号隔离演练",
    })
    submission_id = path_id(submission["submission_id"])
    pending = call(assignment_path + "/gradebook", "teacher")["items"]
    require(any(r["submission_id"] == submission_id and r["status"] == "pending" for r in pending), "评审前应有待批提交")
    review = turn(call, "teacher", "review", "静态评审这份作业", submission_id=submission_id, file_id=attachment_id)
    review_id = path_id(review["review_id"])
    require(review["submission_id"] == submission_id and review["file_id"] == attachment_id and any(
        f["rule"] == "python/undefined-name" and f["line_start"] == 1 for f in review["findings"]
    ), "静态评审未在指定作业第一行发现未定义名称")
    grade = {"score": 85, "comment": "请定义 edge_count 后再输出。"}
    call("/submissions/" + submission_id + "/grade", "teacher", method="PUT", data=grade)
    refs = {
        "assignment_id": assignment_id, "submission_id": submission_id, "attachment_id": attachment_id,
        "review_id": review_id, "run_id": run_id, "artifact_id": artifact_id,
    }
    records = read_records(call, refs)
    require(records["grade"]["status"] == "graded" and all(records["grade"][k] == v for k, v in grade.items()), "学生读回成绩不符")
    require(records["submission"]["assignment_id"] == assignment_id and records["submission"]["revision"] == 1
            and any(f["file_id"] == attachment_id for f in records["submission"]["files"]), "提交快照没有指向正确任务和附件")
    require(records["review"] == review and records["run"] == run, "按编号重读的评审或运行结果不符")
    require(base64.b64decode(records["attachment_b64"]) == code and base64.b64decode(records["artifact_b64"]) == artifact,
            "附件或产物字节不符")
    print(f"T1/S1/R1/T4：任务 {assignment_id}，提交 {submission_id}，评审 {review_id}，学生读回 85 分")

    period = {
        "from": started.isoformat(),
        "to": datetime.now(timezone.utc).isoformat(),
    }
    weekly = call("/classes/c1/weekly-report", "teacher", method="POST", data=period)
    metrics = weekly["metrics"]
    call("/classes/c1/weekly-report", "student", method="POST", data=period, status=403)
    require(weekly["class_id"] == "c1" and metrics["assigned_pairs"] == 4 and metrics["submitted_pairs"] == 1
            and metrics["completion_rate"] == 0.25 and metrics["run_success_rate"] == 1.0 and bool(weekly["summary"]),
            "班级周报未统计到本次 4 应交、1 已交及 1 次成功运行")
    print("E3：班级 c1，4 应交，1 已交，完成率 25%，运行成功率 100%")
    return {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "roles": {role: fixture[0] for role, fixture in accounts.items()},
        "answer": answer,
        "weekly": weekly,
        "refs": refs,
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="隔离部署的 http://127.0.0.1:端口")
    parser.add_argument("receipt", type=Path, help="演练结果 JSON；仅包含合成数据")
    parser.add_argument("--check", action="store_true", help="只以原编号重新核对已有记录，不创建业务数据")
    parser.add_argument("--accounts", type=Path, help="隔离演练的私有账号文件，默认使用本机开发账号")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    if match := re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", base):
        if not 1 <= int(match[1]) <= 65535:
            parser.error("端口需要在 1–65535")
    else:
        parser.error("仅允许 http://127.0.0.1:端口")
    try:
        accounts = ACCOUNTS
        if args.accounts:
            roster = read_accounts(args.accounts)
            accounts = {"admin": roster["u-a01"], "teacher": roster["u-t01"],
                        "student": roster["u-s01"], "other": roster["u-s05"]}
        if args.check:
            receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
            call = client(base, accounts)
            actual = read_records(call, receipt["refs"])
            # Receipts before migration 0013 used these fixed submission rules.
            assignment = receipt["records"]["assignment"]
            if ("allow_late" in actual["assignment"] and "allow_late" not in assignment
                    and "allow_resubmit_after_grade" not in assignment):
                assignment.update(allow_late=False, allow_resubmit_after_grade=True)
            changed = [key for key, value in actual.items() if value != receipt["records"].get(key)]
            require(not changed, f"按原编号重读不一致：{', '.join(changed)}")
            period = {key: receipt["weekly"][key] for key in ("from", "to")}
            weekly = call("/classes/c1/weekly-report", "teacher", method="POST", data=period)
            # as_of is the read time, not part of the persisted classroom data.
            for report in (weekly, receipt["weekly"]):
                report["metrics"].pop("as_of")
            require(weekly["metrics"] == receipt["weekly"]["metrics"], "原时间窗周报指标不符")
            print("按原编号读回任务、提交、成绩、评审与运行；附件和产物字节一致，原时间窗周报指标一致")
        else:
            require(args.receipt.parent.is_dir() and not args.receipt.exists(), "结果目录须存在且结果文件不能已存在")
            receipt = exercise(client(base, accounts), accounts)
            with args.receipt.open("x", encoding="utf-8") as f:
                json.dump(receipt, f, ensure_ascii=False, indent=2)
                f.write("\n")
            print(f"验收记录：{args.receipt}")
    except (ValueError, OSError, KeyError, TypeError, StopIteration) as error:
        parser.exit(1, f"验收失败：{error}\n")


if __name__ == "__main__":
    main()
