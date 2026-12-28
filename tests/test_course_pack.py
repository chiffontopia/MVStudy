"""29/30：随仓库交付的自制课程，经正式 C1/C2、F1 和实验入口验收。"""

import base64
import os
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from alembic import command
from PIL import Image
from sqlalchemy import text

from mvstudy.app import create_app
from mvstudy.domains.experiments.worker import run_forever
from mvstudy.domains.platform.seed import seed
from test_experiment_runs import enqueue, login, private_database, publish, upload

ALGORITHMS = (
    "preprocess", "camera-calib", "image-annotate", "binary-segment", "template-ocr",
    "sobel", "orb", "morphology", "edge", "equalize", "canny", "hough-lines",
    "harris", "hsv-segment", "contours",
)
CASES = {f"cv-{n:02}-{aid}": aid for n, aid in enumerate(ALGORITHMS, 1)}


def install(owner="u-t01"):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "mvstudy.domains.cases.course_pack", "--owner", owner],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


@pytest.fixture(scope="module")
def course(tmp_path_factory):
    with private_database(tmp_path_factory) as config:
        command.upgrade(config, "head")
        app = create_app({"TESTING": True})
        try:
            with app.extensions["session_factory"]() as session:
                seed(session)
            result = install()
            assert result.returncode == 0, result.stderr
            client = app.test_client()
            yield client, login(client, "s01"), login(client, "t01")
        finally:
            app.extensions["engine"].dispose()


def test_published_files_permissions_and_bindings(course):
    client, student, teacher = course
    items = client.get("/api/cases", headers=student).json["items"]
    assert {item["case_id"]: item["version"] for item in items} == dict.fromkeys(CASES, 1)
    for case_id, aid in CASES.items():
        url = f"/api/cases/{case_id}/versions/1"
        detail = client.get(url, headers=student).json
        assert detail["algorithms"] == [{"algorithm_id": aid, "algorithm_version": "1"}]
        visible = detail["materials"]
        assert [m["kind"] for m in visible] == ["lecture", "code", "dataset", "exercise"]
        materials = client.get(url, headers=teacher).json["materials"]
        assert materials[:-1] == visible
        answer = materials[-1]
        assert (answer["kind"], answer["visibility"]) == ("answer", "staff")
        assert client.get(url + "/materials/" + answer["material_id"], headers=student).status_code == 404
        for item in materials:
            assert client.get("/api/files/" + item["file_id"], headers=student).status_code == 404
            raw = client.get("/api/files/" + item["file_id"], headers=teacher)
            assert raw.status_code == 200 and raw.data
            content = client.get(url + "/materials/" + item["material_id"],
                                 headers=teacher if item == answer else student).json
            assert content["available"]
            if item["kind"] == "dataset":
                assert base64.b64decode(content["png_base64"], validate=True) == raw.data
                with Image.open(BytesIO(raw.data)) as img:
                    assert img.format == "PNG" and img.size == (384, 240)
                    img.verify()
            elif item["kind"] == "lecture":
                assert len(content["sections"]) >= 2
            else:
                assert content["text"].strip() == raw.data.decode().strip()


def test_repeat_keeps_current_version_and_files(course):
    client, _, teacher = course
    url = "/api/cases/cv-01-preprocess/versions"
    original = client.get(url + "/1", headers=teacher).json
    updated = client.post(url, headers=teacher, json={**original, "title": "修订版"})
    assert updated.status_code == 201
    files = set(Path(os.environ["FILE_STORAGE_DIR"]).rglob("*"))
    result = install()
    assert result.returncode == 0, result.stderr
    assert set(Path(os.environ["FILE_STORAGE_DIR"]).rglob("*")) == files
    assert client.get(url + "/1", headers=teacher).json == {**original, "current_version": 2}
    assert client.get(url + "/2", headers=teacher).json["title"] == "修订版"
    assert client.get("/api/cases?q=修订版", headers=teacher).json["items"][0]["version"] == 2


def test_unprivileged_or_conflicting_import_leaves_no_partial_course(tmp_path_factory):
    with private_database(tmp_path_factory) as config:
        command.upgrade(config, "head")
        app = create_app({"TESTING": True})
        try:
            with app.extensions["session_factory"]() as session:
                seed(session)
            assert install("u-s01").returncode != 0
            client = app.test_client()
            teacher = login(client, "t01")
            publish(client, teacher, "cv-15-contours", ["sobel"])
            files = Path(os.environ["FILE_STORAGE_DIR"])
            before = {p for p in files.rglob("*") if p.is_file()}
            result = install()
            assert result.returncode != 0 and "cv-15-contours" in result.stderr
            with app.extensions["engine"].connect() as conn:
                assert conn.scalar(text("SELECT count(*) FROM files")) == 1
            assert {p for p in files.rglob("*") if p.is_file()} == before
            remaining = client.get("/api/cases", headers=teacher).get_json()
            assert [i["title"] for i in remaining["items"]] == ["lab"]
        finally:
            app.extensions["engine"].dispose()


@pytest.fixture(scope="module")
def ready(course):
    pytest.importorskip("cv2")
    client, student, _ = course
    response = client.patch("/api/admin/roles/student", headers=login(client, "a01"),
                            json={"permissions": ["case.read", "submission.write", "run.create"]})
    assert response.status_code == 200
    assert run_forever(once=True) == 0
    return client, student, login(client, "s02")


@pytest.mark.parametrize("case_id,aid", CASES.items(), ids=CASES)
def test_run_course_sample_and_compare_standalone_example(ready, tmp_path, case_id, aid):
    client, student, other = ready
    url = f"/api/cases/{case_id}/versions/1"
    detail = client.get(url, headers=student).json
    binding, = detail["algorithms"]
    catalog = client.get(f"/api/algorithms?case_id={case_id}&version=1", headers=student).json
    assert not catalog.get("unavailable"), catalog
    algorithm, = catalog["items"]
    assert binding == {"algorithm_id": aid, "algorithm_version": "1"}
    assert all(algorithm[k] == v for k, v in binding.items())
    assert algorithm["timeout_s"] == 30

    materials = {m["kind"]: url + "/materials/" + m["material_id"] for m in detail["materials"]}
    sample = base64.b64decode(client.get(materials["dataset"], headers=student).json["png_base64"])
    request = {"case_id": case_id, "version": 1, **binding, "params": {},
               "input_file_id": upload(client, student, sample, "sample.png")}
    rid = enqueue(client, student, request)
    assert run_forever(once=True) == 1
    result = client.get(f"/api/runs/{rid}", headers=student).json
    assert result["status"] == "succeeded", result
    output, = result["outputs"]
    assert output["label"] == algorithm["name"]
    file_id = output["file_id"]
    path = f"/api/runs/{rid}/outputs/{file_id}"
    data = client.get(path, headers=student)
    assert data.status_code == 200 and data.data == client.get("/api/files/" + file_id, headers=student).data
    assert client.get(path, headers=other).status_code == 404

    # 只执行仓库里随测试审核的脚本；不执行数据库或用户上传的源码。
    example = Path("backend/mvstudy/domains/cases/course_v1") / aid / "example.py"
    assert client.get(materials["code"], headers=student).json["text"] == example.read_text(encoding="utf-8")
    shutil.copyfile(example, tmp_path / "example.py")
    (tmp_path / "sample.png").write_bytes(sample)
    subprocess.run([sys.executable, "-I", "-X", "utf8", "example.py"], cwd=tmp_path, check=True, timeout=30)
    with Image.open(BytesIO(data.data)) as actual, Image.open(tmp_path / "result.png") as expected:
        assert actual.format == "PNG" and actual.size == expected.size == (384, 240)
        assert actual.mode == expected.mode and actual.tobytes() == expected.tobytes()
        with Image.open(BytesIO(sample)) as source:
            assert actual.convert("RGB").tobytes() != source.convert("RGB").tobytes()
