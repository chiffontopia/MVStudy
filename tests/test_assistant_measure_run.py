"""G5 assertions use Flask/Bearer and independently inspect A3's original PNG."""

from collections import Counter
from io import BytesIO
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from itsdangerous import TimestampSigner
from PIL import Image
from sqlalchemy import text

from mvstudy.domains.experiments.worker import run_forever

from test_assistant_chat import app
from test_assistant_citations import CANNY, course_chat, send
from test_assistant_confirm_run import confirm, grant, prepare
from test_assistant_discovery import discovery, inputs
from test_assistant_experiment_draft import INPUTS, actions
from test_experiment_runs import login


G5 = "/api/assistant/measurements"


@pytest.fixture
def classroom(course_chat):
    client, student, _, model = course_chat
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    return client, student, model


def png(width, height, pixels):
    with Image.new("L", (width, height)) as image, BytesIO() as out:
        image.putdata(pixels)
        image.save(out, "PNG")
        return out.getvalue()


def run_case(client, actor, case_id, params, image=None, conversation=None, *, wait=True):
    case = {"case_id": case_id, "version": 1}
    action, = actions(send(client, actor, [case], "准备实验", draft=case,
                           **({"conversation_id": conversation} if conversation else {})))
    if image is None:
        info = client.get(f"/api/cases/{case_id}/versions/1", headers=actor).json
        material = next(item for item in info["materials"] if item["kind"] == "dataset")
        loaded = client.post(INPUTS, headers=actor, json={**case, "material_id": material["material_id"]})
    else:
        loaded = client.post(INPUTS, headers=actor, data={"file": (BytesIO(image), "fixture.png")})
    assert loaded.status_code == 201, loaded.json
    accepted = confirm(client, actor, prepare(client, actor, {
        **case, "conversation_id": action["conversation_id"], "message_id": action["message_id"],
        "algorithm_id": case_id.split("-", 2)[-1], "algorithm_version": "1",
        "input_file_id": loaded.json["file_id"], "params": params,
    }))
    assert accepted.status_code == 202, accepted.json
    run_id = accepted.json["run_id"]
    target = {"conversation_id": action["conversation_id"], "targets": [
        {key: accepted.json[key] for key in ("run_id", "receipt")},
    ]}
    if not wait:
        return target, None
    assert run_forever(once=True) == 1
    finished = client.get(f"/api/runs/{run_id}", headers=actor).json
    assert finished["status"] == "succeeded", finished
    file_id = finished["outputs"][0]["file_id"]
    result = client.get(f"/api/runs/{run_id}/outputs/{file_id}", headers=actor)
    assert result.status_code == 200, result.json
    return target, result.data


def measure(client, student, selection, **options):
    response = client.post(G5, headers=student, json=selection | options)
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    item, = response.json["items"]
    return item


def values(item):
    return {name: metric["value"] for name, metric in item["metrics"].items()}


def test_default_canny_and_black_input_count_real_edges_and_separate_denominators(classroom):
    client, student, model = classroom
    selection, data = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    with Image.open(BytesIO(data)) as image:
        counts = Counter(image.getdata())
        left = Counter(image.crop((0, 0, 192, 240)).getdata())[255]
        right = Counter(image.crop((192, 0, 384, 240)).getdata())[255]
    assert (left, right, counts[255]) == (559, 0, 559)
    whole = measure(client, student, selection)
    assert whole["size"] == {"width": 384, "height": 240}
    assert values(whole)["edge_pixels"] == left + right
    for x, expected in ((0, left), (192, right)):
        region = {"x": x, "y": 0, "width": 192, "height": 240}
        item = measure(client, student, selection, region=region)
        assert item["region"] == region
        assert values(item)["edge_pixels"] == expected
        assert item["metrics"]["edge_density"]["denominator"] == 46080
        assert item["metrics"]["edge_share"]["denominator"] == 559
    black, image = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150}, png(8, 8, [0] * 64))
    with Image.open(BytesIO(image)) as result:
        assert Counter(result.getdata()) == {0: 64}
    assert values(measure(client, student, black)) == {
        "edge_pixels": 0, "edge_density": 0, "edge_share": None,
    }
    assert not model.inputs


def test_threshold_counts_the_equal_bin_and_inversion_is_complementary(classroom):
    client, student, _ = classroom
    source = png(3, 2, [0, 149, 150, 150, 151, 255])
    for inverted, expected in ((False, 4), (True, 2)):
        selected, data = run_case(client, student, "cv-04-binary-segment",
                                  {"threshold": 150, "invert": inverted}, source)
        with Image.open(BytesIO(data)) as image:
            assert Counter(image.getdata())[255] == expected
        item = measure(client, student, selected)
        assert item["metrics"]["foreground_ratio"]["denominator"] == 6
        assert values(item)["foreground_pixels"] == expected
        grades = item["histograms"]["input"]
        assert len(grades) == 256 and grades[150] == 2 and sum(grades[150:]) == 4
        bare = measure(client, student, selected | {"targets": [{"run_id": item["run_id"]}]})
        assert values(bare) == values(item) and "input" not in bare["histograms"]


def test_morphology_open_counts_nonzero_input_and_removed_positions(classroom):
    client, student, _ = classroom
    pixels = [int(3 <= i % 9 <= 5 and 3 <= i // 9 <= 5) for i in range(81)]
    pixels[10] = 255
    selected, data = run_case(client, student, "cv-08-morphology", {"operation": "open", "kernel_size": 3},
                              png(9, 9, pixels))
    with Image.open(BytesIO(data)) as image:
        assert Counter(image.getdata()) == {0: 72, 255: 9}
        assert image.getpixel((1, 1)) == 0
    item = measure(client, student, selected)
    metrics = values(item)
    assert [metrics[key] for key in ("input_foreground_pixels", "foreground_pixels", "added_pixels", "removed_pixels")] == [
        10, 9, 0, 1,
    ]
    without_source = measure(client, student, selected | {"targets": [{"run_id": item["run_id"]}]})
    assert values(without_source) == {"foreground_pixels": 9, "foreground_ratio": 9 / 81}


def test_equalization_preserves_two_gray_levels_and_measures_changes_not_detail(classroom):
    client, student, _ = classroom
    source = png(8, 8, [100] * 32 + [128] * 32)
    for strength, expected, changed in ((0, {100: 32, 128: 32}, 0), (100, {0: 32, 255: 32}, 64)):
        selected, data = run_case(client, student, "cv-10-equalize", {"strength": strength}, source)
        with Image.open(BytesIO(data)) as image:
            assert Counter(image.getdata()) == expected
        item = measure(client, student, selected)
        bins = item["histograms"]["output"]
        assert len(bins) == 256 and sum(bins) == 64
        assert {level: count for level, count in enumerate(bins) if count} == expected
        assert values(item) == {"gray_min": min(expected), "gray_max": max(expected), "gray_levels": 2, "changed_pixels": changed}
        assert measure(client, student, selected, operations=["histogram"])["metrics"] == {}


def test_followup_measures_selected_right_half_with_teaching_sources_but_no_private_ids(discovery, app):
    client, student, _, server = discovery
    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = True
    assert run_forever(once=True) == 0
    grant(client, login(client, "a01"), "case.read", "run.create")
    prior = "我刚学到弱边可以连上强边。"
    before = send(client, student, [CANNY], prior)
    conversation = before[0][1]["conversation_id"]
    selected, data = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150}, conversation=conversation)
    with Image.open(BytesIO(data)) as image:
        expected = Counter(image.crop((192, 0, 384, 240)).getdata())[255]
    server.mapping = {
        "mapping": None, "needs": ["read_course", "measure_run"],
        "calls": [{"tool": "read_course", "target": "case_1"},
                  {"tool": "measure_run", "target": "run_1", "region": "right_half"}],
    }
    server.calls.clear()
    server.measurements = True
    with app.extensions["engine"].begin() as conn:
        conn.execute(text("ALTER TABLE learning_events ADD CONSTRAINT reject_measurement_event CHECK (tool <> 'measure_run')"))
    events = send(client, student, [], "右半区有多少边缘像素？", **selected)
    measured, = [event["measurement"] for name, event in events if name == "artifact.created"]
    assert measured["region"] == {"x": 192, "y": 0, "width": 192, "height": 240}
    assert values(measured)["edge_pixels"] == expected == 0
    assert any(name == "citation" and event["case_id"] == "cv-11-canny" for name, event in events)
    assert [event["tool"] for name, event in events if name == "tool.completed"] == ["read_course", "measure_run"]
    assert len(server.calls) == 2
    decision, answer = map(inputs, server.calls)
    assert "run_1" in decision and "run_measurements" not in decision
    facts = next(json.loads(message["content"]) for message in server.calls[-1]["messages"]
                 if message["content"].startswith("{") and "run_measurements" in message["content"])
    assert facts["run_measurements"][0]["metrics"]["edge_density"]["denominator"] == 46080
    assert all(field not in decision + answer for field in (
        selected["conversation_id"], selected["targets"][0]["run_id"], selected["targets"][0]["receipt"],
        measured["source"]["file_id"], "cv-11-canny", "image/png",
    ))
    with app.extensions["engine"].begin() as conn:
        pending, = conn.scalars(text("SELECT payload FROM pending_tool_events")).all()
        assert pending["tool"] == "measure_run"
        assert set(pending) == {"event_id", "type", "occurred_at", "user_id", "tool", "status", "run_id"}
        conn.execute(text("ALTER TABLE learning_events DROP CONSTRAINT reject_measurement_event"))
    assert any("所查区域有 0 个白边缘像素" in piece.get("text", "") for name, piece in events if name == "message.delta")
    # Retrying event publication does not rerun measurement and does not send old statistics.
    server.calls.clear()
    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = False
    send(client, student, [CANNY], "复习弱边与强边。", conversation_id=conversation)
    wire = "".join(map(inputs, server.calls))
    assert prior in wire
    assert "右半区有多少边缘像素" not in wire and "所查区域有 0 个白边缘像素" not in wire
    assert "run_measurements" not in wire
    correction = "我更正：不能凭强度认定每条弱边都保留。"
    send(client, student, [], correction, conversation_id=conversation)
    server.calls.clear()
    send(client, login(client, "s01"), [], "刚才的纠正是什么？", conversation_id=conversation)
    wire = "".join(map(inputs, server.calls))
    assert correction in wire
    assert "所查区域有 0 个白边缘像素" not in wire
    with app.extensions["engine"].connect() as conn:
        assert conn.execute(text("SELECT event_id,run_id,status FROM learning_events WHERE tool='measure_run'")).all() == [
            (pending["event_id"], pending["run_id"], "succeeded"),
        ]
    assert len(client.get("/api/runs", headers=student).json["items"]) == 1


def test_rechecks_association_and_files_and_recovers_only_from_genuine_expired_receipt(classroom, app, monkeypatch):
    client, student, _ = classroom
    params = {"threshold": 150, "invert": False}
    original = png(3, 2, [0, 149, 150, 150, 151, 255])
    selected, result = run_case(client, student, "cv-04-binary-segment", params, original)
    target, = selected["targets"]
    request = lambda headers=student, **fields: client.post(G5, headers=headers, json=selected | fields)
    assert request(headers={}).status_code == 401
    assert request(headers=login(client, "s02")).status_code == 404
    assert request(conversation_id="some-other-chat").status_code == 404
    assert request(targets=[{**target, "receipt": "forged." + target["receipt"]}]).status_code == 400
    for region in ({"x": 0, "y": 0, "width": 0, "height": 2}, {"x": 2, "y": 0, "width": 2, "height": 2}):
        assert request(region=region).status_code == 400
    assert request(operations=["execute"]).status_code == 400
    assert request(operations=["histogram", "histogram"]).status_code == 400
    assert set(client.get(f'/api/runs/{target["run_id"]}', headers=student).json) == {
        "run_id", "status", "outputs", "elapsed_ms", "error",
    }

    with monkeypatch.context() as time:
        now = int(datetime.now(timezone.utc).timestamp())
        time.setattr(TimestampSigner, "get_timestamp", lambda _self: now + 3700)
        expired = measure(client, student, selected)
        assert expired["histograms"] == {} and values(expired)["foreground_pixels"] == 4
        assert request(targets=[{**target, "receipt": "fake" + target["receipt"]}]).status_code == 400

    # Simulate faults at the authorized test volume, then observe the HTTP responses.
    objects = [path for path in Path(app.config["FILE_STORAGE_DIR"]).glob("*/*") if path.is_file()]
    input_path, = [path for path in objects if path.read_bytes() == original]
    output_path, = [path for path in objects if path.read_bytes() == result]
    input_path.unlink()
    partial = measure(client, student, selected)
    assert partial["input_basis"] == "input_unavailable" and values(partial)["foreground_pixels"] == 4
    input_path.write_bytes(png(2, 2, [0] * 4))
    assert request().status_code == 503
    input_path.write_bytes(original)
    output_path.write_bytes(png(3, 2, [127] * 6))
    assert request().status_code == 503
    output_path.unlink()
    assert request().status_code == 503
    grant(client, login(client, "a01"), "run.create")
    assert request().status_code == 403


def test_existing_run_is_optional_evidence_and_does_not_lock_new_questions_to_its_case(discovery, app):
    client, student, _, server = discovery
    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = True
    assert run_forever(once=True) == 0
    grant(client, login(client, "a01"), "case.read", "run.create")
    selected, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    server.mapping = {"kind": "learn", "primary": "morphological_opening", "related": []}
    events = send(client, student, [], "怎样去掉孤点保留主体？", **selected)
    cite, = [event for name, event in events if name == "citation"]
    assert (cite["case_id"], cite["locator"], cite["recommendation"]) == (
        "cv-08-morphology", "两种操作顺序", "primary",
    )
    assert "course_dictionary" in inputs(server.calls[0])
    assert not any(name == "artifact.created" or event.get("tool") == "measure_run" for name, event in events)
    assert "run_measurements" not in inputs(server.calls[-1])


def test_failed_runs_have_no_metrics_and_other_courses_only_report_pixel_dimensions(classroom, app):
    client, student, _ = classroom
    original = png(3, 2, [50, 100, 150, 180, 200, 255])
    pending, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150}, original, wait=False)
    request = lambda: client.post(G5, headers=student, json=pending)
    assert request().status_code == 409
    paths = Path(app.config["FILE_STORAGE_DIR"]).glob("*/*")
    source, = [path for path in paths if path.is_file() and path.read_bytes() == original]
    source.unlink()
    assert run_forever(once=True) == 1
    assert client.get(f'/api/runs/{pending["targets"][0]["run_id"]}', headers=student).json["status"] == "failed"
    assert request().status_code == 409
    other, data = run_case(client, student, "cv-09-edge", {"low": 50, "high": 150})
    with Image.open(BytesIO(data)) as image:
        size = dict(zip(("width", "height"), image.size))
        assert 127 in Counter(image.getdata()) or 128 in Counter(image.getdata())
    item = measure(client, student, other)
    assert item["size"] == size and item["metrics"] == item["histograms"] == {}
