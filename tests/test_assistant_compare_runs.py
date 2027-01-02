"""G5 comparisons independently check the two downloaded original PNGs."""

from collections import Counter
from io import BytesIO
import json
import logging
from pathlib import Path

from PIL import Image

from mvstudy.domains.experiments.worker import run_forever

from test_assistant_chat import app
from test_assistant_citations import CANNY, course_chat, send
from test_assistant_confirm_run import grant
from test_assistant_discovery import discovery, inputs
from test_assistant_measure_run import G5, classroom, png, run_case
from test_experiment_runs import login


def compare(client, student, a, b, **options):
    response = client.post(G5, headers=student, json={
        "conversation_id": a["conversation_id"], "targets": a["targets"] + b["targets"], **options,
    })
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    return response.json


def pixels(data):
    with Image.open(BytesIO(data)) as image:
        return list(image.getdata())


def test_threshold_compare_counts_equality_bin_and_reverses_the_baseline(classroom):
    client, student, _ = classroom
    image = png(3, 2, [0, 149, 150, 150, 151, 255])
    a, before = run_case(client, student, "cv-04-binary-segment", {"threshold": 150, "invert": False}, image)
    b, after = run_case(client, student, "cv-04-binary-segment", {"threshold": 151, "invert": False}, image,
                        a["conversation_id"])
    assert Counter(pixels(before))[255] - Counter(pixels(after))[255] == Counter(pixels(image))[150] == 2
    for baseline, changed, added, removed in ((a, b, 0, 2), (b, a, 2, 0)):
        result = compare(client, student, baseline, changed)
        assert [item["run_id"] for item in result["items"]] == [
            baseline["targets"][0]["run_id"], changed["targets"][0]["run_id"],
        ]
        comparison = result["comparison"]
        assert comparison["scope"] == "binary_mask"
        assert {key: metric["value"] for key, metric in comparison["metrics"].items()} == {
            "added_pixels": added, "removed_pixels": removed, "net_pixels": added - removed,
        }
        assert comparison["attribution"]["kind"] == "single_parameter"
        assert comparison["attribution"]["parameter"] == "threshold"
    assert len(client.get("/api/runs", headers=student).json["items"]) == 2


def test_chat_resolves_only_unique_run_references_and_keeps_comparison_read_only(discovery, app):
    client, student, _, server = discovery
    app.config.update(ASSISTANT_CHAT_MEASUREMENTS_ENABLED=True, ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED=True)
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    a, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    conversation = a["conversation_id"]
    b, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80}, conversation=conversation)
    server.mapping = {"mapping": None, "needs": ["compare_runs"],
                      "calls": [{"tool": "compare_runs", "target": "pair_1"}]}
    events = send(client, student, [], "比较第二次和第一次运行的右半区", conversation_id=conversation)
    pair, = [data["comparison"] for name, data in events if name == "artifact.created"]
    assert [item["run_id"] for item in pair["items"]] == [b["targets"][0]["run_id"], a["targets"][0]["run_id"]]
    assert pair["comparison"]["reason"] == "input_unverified"  # Both authorized outputs, no recovered receipt.
    assert [item["metrics"]["edge_pixels"]["value"] for item in pair["items"]] == [474, 0]
    assert all(item["region"] == {"x": 192, "y": 0, "width": 192, "height": 240} for item in pair["items"])

    for region in ({}, {"region": "left_half"}, {"region": "right_half"}):
        server.mapping["calls"][0] = {"tool": "compare_runs", "target": "pair_1", **region}
        multiple = send(client, student, [], "请比较两次运行的左半区和右半区", conversation_id=conversation,
                        targets=a["targets"] + b["targets"])
        assert any(name == "action.required" and data["kind"] == "needs_input" for name, data in multiple)
        assert not any(name == "artifact.created" for name, _ in multiple)
    server.mapping["calls"][0].pop("region")

    server.mapping |= {"experiment": {"mode": "suggest", "params": {"high": 100}}}
    events = send(client, student, [], "比较两项，并提个继续实验的方案：高阈值 100 会怎样？",
                  conversation_id=conversation, targets=a["targets"] + b["targets"],
                  draft={**CANNY, "revision": 6, "algorithm_id": "canny", "algorithm_version": "1",
                         "params": {"low": 50, "high": 80}})
    draft, = [data for name, data in events if name == "action.required"]
    assert draft["kind"] == "experiment_draft" and draft["params"] == {"high": 100} and not draft["apply"]
    assert len(client.get("/api/runs", headers=student).json["items"]) == 2

    c, _ = run_case(client, student, "cv-09-edge", {"low": 50, "high": 150}, conversation=conversation)
    server.calls.clear()
    events = send(client, student, [], "比较这两次实验", conversation_id=conversation)
    assert any(name == "action.required" and data["kind"] == "needs_input" for name, data in events)
    assert not server.calls

    server.mapping = {"mapping": None, "needs": ["read_course", "compare_runs"], "calls": [
        {"tool": "compare_runs", "target": "pair_1"},
        {"tool": "read_course", "target": "case_1"}, {"tool": "read_course", "target": "case_2"},
    ]}
    events = send(client, student, [], "比较两次实验的强弱分档和弱边追踪", conversation_id=conversation,
                  targets=c["targets"] + b["targets"])
    pair, = [data["comparison"] for name, data in events if name == "artifact.created"]
    assert pair["comparison"]["reason"] == "output_semantics"
    assert {data["case_id"] for name, data in events if name == "citation"} == {"cv-09-edge", "cv-11-canny"}

    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = False
    server.calls.clear()
    server.mapping = {"mapping": None, "needs": [], "calls": []}
    events = send(client, student, [], "比较 A 和 B 的结果", conversation_id=conversation,
                  targets=a["targets"] + b["targets"])
    assert not any(name == "artifact.created" for name, _ in events)
    assert all(phrase not in "\n".join(map(inputs, server.calls))
               for phrase in ('"run_comparison":', '"edge_pixels":', '"added_pixels":'))


def test_equalization_compares_gray_histograms_and_positions_without_foreground(classroom):
    client, student, _ = classroom
    image = png(8, 8, [100] * 32 + [128] * 32)
    a, before = run_case(client, student, "cv-10-equalize", {"strength": 0}, image)
    b, after = run_case(client, student, "cv-10-equalize", {"strength": 100}, image, a["conversation_id"])
    result = compare(client, student, a, b)
    assert result["comparison"]["scope"] == "aligned_gray"
    assert result["comparison"]["metrics"] == {
        "changed_pixels": {"unit": "px", "value": sum(x != y for x, y in zip(pixels(before), pixels(after)))},
    }
    assert result["comparison"]["metrics"]["changed_pixels"]["value"] == 64
    for item, raw, expected in zip(result["items"], (before, after), ({100: 32, 128: 32}, {0: 32, 255: 32})):
        assert Counter(pixels(raw)) == expected
        assert {i: n for i, n in enumerate(item["histograms"]["output"]) if n} == expected
        assert "foreground_pixels" not in item["metrics"]


def test_model_gets_compact_exact_histogram_totals_and_the_entire_current_question(discovery, app, caplog):
    client, student, _, server = discovery
    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = True
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    original = png(32, 16, [*range(256), *([70] * 256)])
    a, before = run_case(client, student, "cv-10-equalize", {"strength": 0}, original)
    b, after = run_case(client, student, "cv-10-equalize", {"strength": 100}, original, a["conversation_id"])
    server.mapping = {"mapping": None, "needs": ["compare_runs"],
                      "calls": [{"tool": "compare_runs", "target": "pair_1"}]}
    marker = "末尾约束：分布改变不等于细节增多。"
    question = "请比较两次均衡化的灰度分布。" + "核对灰度档位" * 560 + marker
    with caplog.at_level(logging.INFO, logger="mvstudy.domains.assistant.request_budget"):
        events = send(client, student, [], question, conversation_id=a["conversation_id"],
                      targets=a["targets"] + b["targets"])
    artifact, = [value["comparison"] for name, value in events if name == "artifact.created"]
    assert all(len(item["histograms"]["output"]) == 256 for item in artifact["items"])
    taught, = (json.loads(item["content"])["run_comparison"] for item in server.calls[-1]["messages"]
               if item["content"].startswith("{") and '"run_comparison":' in item["content"])
    for item, raw in zip(taught["items"], [before, after]):
        assert item["histograms"]["output"]["bin_width"] == 16
        independent = Counter(value // 16 for value in pixels(raw))
        assert item["histograms"]["output"]["counts"] == [independent[i] for i in range(16)]
        assert item["metrics"]["gray_levels"]["value"] == len(set(pixels(raw)))
    assert all(call["messages"][-1]["content"] == question for call in server.calls)
    assert "G3 teaching estimated input=" in caplog.text and "reserved_output=1200" in caplog.text
    assert marker not in caplog.text


def test_comparison_limits_keep_actual_outputs_but_do_not_invent_alignment_or_parameters(classroom):
    client, student, _ = classroom
    a, before = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    conversation = a["conversation_id"]
    b, after = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80}, conversation=conversation)
    result = compare(client, student, a, b)
    before, after = pixels(before), pixels(after)
    expected = (
        sum(x == 0 and y == 255 for x, y in zip(before, after)),
        sum(x == 255 and y == 0 for x, y in zip(before, after)),
        after.count(255) - before.count(255),
    )
    metrics = result["comparison"]["metrics"]
    assert [metrics[name]["value"] for name in ("added_pixels", "removed_pixels", "net_pixels")] == list(expected)
    assert expected[2] == expected[0] - expected[1]
    print(f"Canny independent PNG: {[sum(p == 255 for p in im) for im in (before, after)]}; "
          f"added/removed/net={expected}; halves="
          f"{[[sum(p == 255 and (i % 384 < 192) == left for i, p in enumerate(im)) for left in (True, False)] for im in (before, after)]}")
    no_receipt = b | {"targets": [{k: v for k, v in b["targets"][0].items() if k != "receipt"}]}
    different_case, three_levels = run_case(client, student, "cv-09-edge", {"low": 50, "high": 150},
                                           conversation=conversation)
    assert set(pixels(three_levels)) == {0, 128, 255}
    different_input, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80},
                                  png(384, 240, [0] * (384 * 240)), conversation)
    different_size, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80},
                                 png(8, 8, [0] * 64), conversation)
    multiple, _ = run_case(client, student, "cv-11-canny", {"low": 40, "high": 80}, conversation=conversation)
    assert compare(client, student, a, multiple)["comparison"]["attribution"]["kind"] == "multiple_parameters"
    for target, reason in ((different_case, "output_semantics"), (no_receipt, "input_unverified"),
                           (different_input, "input_mismatch"), (different_size, "size_mismatch")):
        compared = compare(client, student, a, target)
        assert compared["comparison"] == {"scope": "output_only", "reason": reason, "metrics": {},
                                           "attribution": {"kind": "unverified"}}
        assert len(compared["items"]) == 2
    threshold, _ = run_case(client, student, "cv-04-binary-segment", {"threshold": 150, "invert": False},
                            conversation=conversation)
    inverted, _ = run_case(client, student, "cv-04-binary-segment", {"threshold": 150, "invert": True},
                           conversation=conversation)
    assert compare(client, student, threshold, inverted)["comparison"]["reason"] == "polarity_mismatch"
    assert len(client.get("/api/runs", headers=student).json["items"]) == 8


def test_unavailable_pair_never_returns_two_results_and_valid_run_can_still_be_read(classroom, app):
    client, student, _ = classroom
    a, output = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    conversation = a["conversation_id"]
    b, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80},
                    png(3, 2, [2, 3, 4, 5, 6, 7]), conversation, wait=False)
    orphan, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150}, wait=False)
    request = lambda targets, actor: client.post(G5, headers=actor, json={
        "conversation_id": conversation, "targets": a["targets"] + targets,
    })
    assert request(b["targets"], student).status_code == 409
    assert request(b["targets"], login(client, "s02")).status_code == 404
    assert request(orphan["targets"], student).status_code == 404
    assert request(a["targets"], student).status_code == 400
    source, = [file for file in Path(app.config["FILE_STORAGE_DIR"]).glob("*/*") if file.is_file()
               and file.read_bytes() == png(3, 2, [2, 3, 4, 5, 6, 7])]
    source.unlink()
    assert run_forever(once=True) == 1
    assert run_forever(once=True) == 1
    assert client.get(f"/api/runs/{b['targets'][0]['run_id']}", headers=student).json["status"] == "failed"
    assert request(b["targets"], student).status_code == 409
    assert client.post(G5, headers=student, json=a).status_code == 200
    # Erase the fixture bytes for the baseline from this test's private file volume.
    c, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 81}, conversation=conversation)
    for file in Path(app.config["FILE_STORAGE_DIR"]).glob("*/*"):
        if file.is_file() and file.read_bytes() == output:
            file.unlink()
    assert request(c["targets"], student).status_code == 503
    assert client.post(G5, headers=student, json=c).status_code == 200
    grant(client, login(client, "a01"), "run.create")
    assert request(c["targets"], student).status_code == 403


def test_chat_compares_the_selected_pair_with_local_pngs_and_separate_teaching_facts(discovery, app):
    client, student, _, server = discovery
    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = True
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    a, before = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    b, after = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80}, conversation=a["conversation_id"])
    server.mapping = {
        "mapping": None, "needs": ["read_course", "compare_runs"],
        "calls": [{"tool": "read_course", "target": "case_1"},
                  {"tool": "compare_runs", "target": "pair_1", "region": "right_half"}],
    }
    server.calls.clear()
    server.run_comparisons = True
    events = send(client, student, [], "对比这两次右半区，原来我估计有 999 条白边缘像素。",
                  conversation_id=a["conversation_id"], targets=a["targets"] + b["targets"])
    artifact, = [data["comparison"] for name, data in events if name == "artifact.created"]
    results = artifact["items"]
    right = [i for i in range(len(pixels(before))) if i % 384 >= 192]
    expected = [sum(data[i] == 255 for i in right) for data in (pixels(before), pixels(after))]
    assert expected[0] == 0 < expected[1]
    assert [item["metrics"]["edge_pixels"]["value"] for item in results] == expected
    assert [event["tool"] for name, event in events if name == "tool.completed"] == ["read_course", "compare_runs"]
    assert any(name == "citation" and data["locator"] == "从强边出发追踪弱边" for name, data in events)
    reply = "".join(data["text"] for name, data in events if name == "message.delta")
    assert f"A 有 {expected[0]} 个白边缘像素，B 有 {expected[1]} 个" in reply and "999" not in reply
    assert next(i for i, (name, _) in enumerate(events) if name == "artifact.created") < next(
        i for i, (name, _) in enumerate(events) if name == "message.delta")
    decision, answer = map(inputs, server.calls)
    facts = next(json.loads(message["content"]) for message in server.calls[-1]["messages"]
                 if message["content"].startswith("{") and "run_comparison" in message["content"])
    assert facts["run_comparison"]["comparison"]["attribution"] == {
        "kind": "single_parameter", "parameter": "high", "direction": "decreased",
    }
    assert "pair_1" in decision and "run_comparison" not in decision
    for item, target in zip(results, a["targets"] + b["targets"]):
        assert all(value not in decision + answer for value in (
            target["run_id"], target["receipt"], item["source"]["file_id"], "cv-11-canny", a["conversation_id"],
        ))
    assert len(client.get("/api/runs", headers=student).json["items"]) == 2


def test_chat_stops_before_explaining_when_a_selected_png_is_missing(discovery, app):
    client, student, _, server = discovery
    app.config["ASSISTANT_CHAT_MEASUREMENTS_ENABLED"] = True
    grant(client, login(client, "a01"), "case.read", "run.create")
    assert run_forever(once=True) == 0
    a, before = run_case(client, student, "cv-11-canny", {"low": 50, "high": 150})
    b, _ = run_case(client, student, "cv-11-canny", {"low": 50, "high": 80}, conversation=a["conversation_id"])
    for file in Path(app.config["FILE_STORAGE_DIR"]).glob("*/*"):
        if file.is_file() and file.read_bytes() == before:
            file.unlink()
    server.calls.clear()
    server.run_comparisons = True
    events = send(client, student, [], "对比这两次", conversation_id=a["conversation_id"],
                  targets=a["targets"] + b["targets"])
    assert not any(name == "artifact.created" for name, _ in events)
    assert any(name == "action.required" and "单独查看" in data["message"] for name, data in events)
    assert len(server.calls) == 1  # No teaching model call with an unavailable pair.
    assert client.post(G5, headers=student, json=b).status_code == 200
