"""Loopback upstream for testing the real Chat Completions adapter."""

import json
import sys
from time import sleep
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class DiscoveryUpstream(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (self.path != "/v1/chat/completions" or body.get("tools")
                or self.headers.get("Authorization") != "Bearer fixture-only"):
            self.send_error(400)
            return
        self.server.calls.append(body)
        if not body.get("stream"):
            proposal = self.server.plans.pop(0) if self.server.plans else self.server.mapping
            if self.server.measurements:
                question = body["messages"][-1]["content"]
                if "右半区" in question or "分析这次实验" in question:
                    measurement = {"tool": "measure_run", "target": "run_1"}
                    if "右半区" in question:
                        measurement["region"] = "right_half"
                    proposal = {"mapping": None, "needs": ["read_course", "measure_run"],
                                "calls": [{"tool": "read_course", "target": "case_1"}, measurement]}
            if self.server.experiment:
                question = body["messages"][-1]["content"]
                if "准备" in question:
                    proposal = {"mapping": None, "needs": [], "calls": [],
                                "experiment": {"mode": "prepare", "target": "case_1"}}
                elif "会怎样" in question or "改为" in question:
                    mode = "suggest" if "会怎样" in question else "apply"
                    value = 160 if mode == "suggest" else 80
                    proposal = {"mapping": None, "needs": [], "calls": [],
                                "experiment": {"mode": mode, "params": {"high": value}}}
            if self.server.run_comparisons and "对比" in body["messages"][-1]["content"]:
                pairing = {"tool": "compare_runs", "target": "pair_1"}
                if "右半区" in body["messages"][-1]["content"]:
                    pairing["region"] = "right_half"
                proposal = {"mapping": None, "needs": ["read_course", "compare_runs"],
                            "calls": [{"tool": "read_course", "target": "case_1"}, pairing]}
            if "kind" in proposal:
                read = proposal["kind"] in {"learn", "use", "compare"}
                proposal = {"mapping": proposal, "needs": ["read_course"] if read else [],
                            "calls": [{"tool": "read_course", "target": "recommended"}] if read else []}
            response = {
                "id": "fixed", "object": "chat.completion", "created": 1, "model": "fixture",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(proposal, ensure_ascii=False),
                }}],
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(response).encode())
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        reply = "弱边能连到强边才会保留。"
        if self.server.measurements:
            for message in body["messages"]:
                content = message["content"]
                if content.startswith("{") and '"run_measurements"' in content:
                    measured = json.loads(content)["run_measurements"][0]["metrics"]
                    if "edge_pixels" in measured:
                        reply = f"所查区域有 {measured['edge_pixels']['value']} 个白边缘像素。弱边能连到强边才会保留。"
        if self.server.experiment:
            question = body["messages"][-1]["content"]
            if "会怎样" in question:
                reply = "提高高阈值会让更少的像素成为强边，弱边也可能失去可连接的强边。可以用 160 作比较。"
            elif "改为" in question:
                reply = "高阈值改为 80，低阈值保持 50。"
            elif "准备" in question:
                reply = "用同一张图分别比较两组阈值，观察哪些弱边能保留。"
        if self.server.compare:
            evidence = [json.loads(item["content"]) for item in body["messages"]
                        if item["content"].startswith('{"course_excerpts":')]
            if evidence and len(evidence[0].get("algorithm_facts", [])) == 2:
                reply = "第 9 课把双阈值之间的边缘分为灰色，第 11 课只保留连到强边的弱边。打开对应案例，点击「启动实验」。"
            sleep(1.2)
        if self.server.run_comparisons:
            for message in body["messages"]:
                content = message["content"]
                if not (content.startswith("{") and '"run_comparison"' in content):
                    continue
                measured = json.loads(content)["run_comparison"]
                if measured["comparison"]["scope"] == "output_only":
                    reply = "只能分别看两次产物；现有依据不能用于对齐归因。"
                elif all("edge_pixels" in item["metrics"] for item in measured["items"]):
                    a, b = (item["metrics"]["edge_pixels"]["value"] for item in measured["items"])
                    reply = (f"以实测为准：A 有 {a} 个白边缘像素，B 有 {b} 个。"
                             "降低高阈值会让更多响应成为强边起点；中间档弱边仍要能连到强边才保留。")
        for delta, reason in [
            ({"role": "assistant", "content": reply}, None), ({}, "stop"),
        ]:
            chunk = {"id": "fixed", "object": "chat.completion.chunk", "created": 1, "model": "fixture",
                     "choices": [{"index": 0, "finish_reason": reason, "delta": delta}]}
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


def upstream(port=0, *, compare=False, experiment=False, measurements=False, run_comparisons=False):
    server = ThreadingHTTPServer(("127.0.0.1", port), DiscoveryUpstream)
    server.compare = compare
    server.experiment = experiment
    server.measurements = measurements
    server.run_comparisons = run_comparisons
    server.calls = []
    server.plans = []
    server.mapping = {"kind": "learn", "primary": "hysteresis_thresholding", "related": []}
    if compare:
        server.mapping = {
            "mapping": {"kind": "compare", "primary": "hysteresis_thresholding",
                        "related": ["dual_threshold_classification"]},
            "needs": ["read_course", "list_algorithms"],
            "calls": [{"tool": tool, "target": "recommended"} for tool in ["read_course", "list_algorithms"]],
        }
    return server


if __name__ == "__main__":
    with upstream(int(sys.argv[1]), compare="compare" in sys.argv[2:],
                  experiment="experiment" in sys.argv[2:], measurements="measurements" in sys.argv[2:],
                  run_comparisons="run_comparisons" in sys.argv[2:]) as server:
        server.serve_forever()
