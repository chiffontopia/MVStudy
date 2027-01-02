"""Strict loopback Chat Completions peer for the six-step acceptance."""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import sleep

FIRST = "同样暗的两条边为什么只留一条"
RIGHT = "右半区有多少边缘像素？"
SUGGEST = "降低高阈值呢"
COMPARE = "对比这两次右半区"
RETURN = "只降低低阈值就一定保留吗"
OPEN = "从强边出发，弱边需要与强边连通才保留。"
END = "左侧弱边连到上方强边，右侧孤立弱边消失。"
PAUSE = "先保存这段关于强边的说明。"
TAIL = "这一段不应出现在已停止的回复中。"


def inputs(body):
    messages = body["messages"]
    facts = {}
    for message in messages:
        content = message["content"]
        if content.startswith("{"):
            facts.update(json.loads(content))
    return (messages[-1]["content"], facts,
            [m["content"] for m in messages[:-1] if m["role"] in {"user", "assistant"}])


def decision(question, facts, history):
    proposal = {"mapping": None, "needs": [], "calls": []}
    if question == FIRST:
        assert "hysteresis_thresholding" in json.dumps(facts["course_dictionary"])
        assert not facts["resources"]
        proposal["mapping"] = {"kind": "learn", "primary": "hysteresis_thresholding", "related": []}
        proposal["calls"] = [{"tool": "read_course", "target": "recommended"}]
    if question == RIGHT:
        assert "run_1" in facts["resources"]
        proposal["calls"] = [{"tool": "measure_run", "target": "run_1", "region": "right_half"}]
    if question == SUGGEST:
        assert facts["experiment_draft"]["params"] == {"low": 50, "high": 150}
        assert FIRST in history and RIGHT in history
        proposal["experiment"] = {"mode": "suggest", "params": {"high": 80}}
    if question == COMPARE:
        assert "pair_1" in facts["resources"]
        proposal["calls"] = [{"tool": "compare_runs", "target": "pair_1", "region": "right_half"}]
    proposal["needs"] = [call["tool"] for call in proposal["calls"]]
    assert set(proposal["needs"]) <= set(facts["available_tools"])
    return json.dumps(proposal, ensure_ascii=False)


def teaching(question, facts, history):
    if question == FIRST:
        assert any("强响应是起点" in item["text"] for item in facts["course_excerpts"])
        return [(OPEN, 4), ("\n\n" + END, 0)]
    if question == RIGHT:
        item, = facts["run_measurements"]
        assert item["region"]["x"] == item["size"]["width"] // 2 and "source" not in item
        return [(f"右半区有 {item['metrics']['edge_pixels']['value']} 个白边缘像素。", 0)]
    if question == SUGGEST:
        assert facts["experiment_parameters"] == {"low": 50, "high": 150}
        high = facts["experiment_suggestion"]["high"]
        return [(f"可以试试高阈值 {high}，看右侧是否出现强边起点。", 0)]
    if question == COMPARE:
        pair = facts["run_comparison"]
        a, b = (item["metrics"]["edge_pixels"]["value"] for item in pair["items"])
        data = pair["comparison"]
        added = data["metrics"]["added_pixels"]["value"]
        assert data["attribution"] == {"kind": "single_parameter", "parameter": "high", "direction": "decreased"}
        return [(f"右半区从 {a} 到 {b}，新增 {added} 个白边缘像素。降低高阈值让更多响应成为强边起点，弱边仍需与强边连通。", 0)]
    if question == RETURN:
        assert FIRST in history and COMPARE in history
        assert any("强边起点" in message and "新增" in message for message in history)
        assert not {"experiment_parameters", "experiment_suggestion", "run_comparison", "run_measurements"} & facts.keys()
        return [("不一定。两次右半区对比讨论的是强边起点；只降低低阈值，更多响应能成为候选弱边，但仍要连到强边。重登后没有当时的参数回执，不能复原实参。", 0)]
    if question in {"停止后还会写入吗？", "断开后还会写入吗？", "删除后还会写入吗？"}:
        return [(PAUSE, 2.5), (TAIL, 0)]
    if question == "停止后怎么继续？":
        assert PAUSE not in history
        return [("可以继续提问；未完成的回复不作依据。", 0)]
    if question == "上游掉线时如何恢复？":
        return [(PAUSE, 0), (None, 0)]
    raise ValueError("unexpected teaching turn")


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        try:
            assert self.path == "/v1/chat/completions"
            assert self.headers.get("Authorization") == "Bearer fixture-only"
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert not body.get("tools")
            question, facts, history = inputs(body)
            stream = bool(body.get("stream"))
            chunks = teaching(question, facts, history) if stream else None
            plan = None if stream else decision(question, facts, history)
        except (AssertionError, KeyError, ValueError, TypeError) as error:
            # Log the assertion location, not the request or supplied data.
            line = sys.exc_info()[2]
            while line.tb_next:
                line = line.tb_next
            print(f"fixture rejected request: {type(error).__name__} at {line.tb_lineno}", flush=True)
            self.send_error(400)
            return
        print(f"{'teaching' if stream else 'decision'} accepted", flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
        self.end_headers()

        def response(kind, data, finish):
            return {"id": "fixed", "object": kind, "created": 1, "model": "fixture",
                    "choices": [{"index": 0, "finish_reason": finish, **data}]}

        if not stream:
            data = {"message": {"role": "assistant", "content": plan}}
            self.wfile.write(json.dumps(response("chat.completion", data, "stop")).encode())
            return

        def event(delta, finish=None):
            frame = response("chat.completion.chunk", {"delta": delta}, finish)
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
            self.wfile.flush()

        try:
            for content, delay in chunks:
                if content is None:  # Intentional upstream EOF.
                    return
                event({"role": "assistant", "content": content})
                sleep(delay)
            event({}, "stop")
            self.wfile.write(b"data: [DONE]\n\n")
        except (BrokenPipeError, ConnectionResetError):
            pass  # Deliberate stop or disconnect.


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Fixture) as server:
        server.serve_forever()
