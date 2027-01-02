"""Ticket 47: serve the real application with a loopback-only, guarded G3 QA process."""

import argparse
import json
import logging
import os
import re
from pathlib import Path

from importlib import import_module
from werkzeug.middleware.shared_data import SharedDataMiddleware
from werkzeug.serving import run_simple

from mvstudy.app import create_app
from mvstudy.domains.assistant import chat_model
from mvstudy.domains.assistant.case_discovery import CONCEPTS
from mvstudy.domains.cases.content import split_markdown

from live_guard import Budget, OutboundRejected, guarded_chat, settings
from model_check import CASES, LESSONS, check_answer, masked_decision


ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = dict(enumerate([
    "同样暗的两条边为什么只留一条",
    "右半区有多少边缘像素？",
    "降低高阈值呢",
    "对比这两次右半区",
    "只降低低阈值就一定保留吗",
    "09 双阈值分档和 11 Canny 弱边追踪有什么不同，为什么一张保留了灰线？",
    next(c["question"] for c in CASES if c["id"] == "22"),
    next(c["question"] for c in CASES if c["id"] == "15"),
], 1))
EXP = {"experiment_draft", "experiment_parameters", "experiment_suggestion"}
TOOLS = {"read_course", "measure_run", "compare_runs"}
KEYS = {
    "role", "resources", "available_tools", "previous_checks", "optional_run_lessons",
    "tool", "targets", "status", "course_excerpts", "excerpt", "case", "text",
    "rules", "params", "focus", "low", "high", "type", "minimum", "maximum", "default", "description",
    "run_measurements", "run_comparison", "evidence_limits", "items", "comparison", "reason", "attribution",
    "kind", "scope", "parameter", "direction", "size", "region", "x", "y", "width", "height", "histograms",
    "input_basis", "metrics", "nonzero_bins", "bin_width", "counts", "value", "unit", "denominator",
    "added_pixels", "removed_pixels", "net_pixels", "edge_pixels", "edge_density", "edge_share",
    *EXP,
}
WORDS = {
    "student", "available", "partial", "no_evidence", "not_deployed", "not_found", "no_match",
    "missing", "budget", "failed", "integer", "低阈值", "高阈值", "low", "high", "verified",
    "receipt_missing", "input_unavailable", "px", "ratio", "output_only", "binary_mask", "aligned_gray",
    "unverified", "single_parameter", "multiple_parameters", "same_parameters", "decreased", "increased",
    "input_unverified", "input_mismatch", "size_mismatch", "output_semantics", "polarity_mismatch",
    "course_incomplete", "evidence_incomplete", "evidence_budget", "measurement_not_supported",
    "decision_unavailable", "decision_rejected", "course_unavailable", "tools_unavailable", "scope_changed",
    *TOOLS,
}
BLOCK = re.compile(r"https?://|\b(?:cv-\d\d-[a-z-]+|u-[sta]\d+|[a-f0-9]{24,}|[A-Za-z0-9_-]{80,})\b", re.I)
ALIAS = re.compile(r"(?:case_[1-3]|run_1|pair_1)")


def need(condition, reason):
    if not condition:
        raise OutboundRejected(reason)


def paragraphs():
    result = set()
    for directory in LESSONS.iterdir():
        if not directory.is_dir():
            continue
        for part in split_markdown((directory / "lesson.md").read_text(encoding="utf-8")):
            if part["text"].strip():
                result.add(part["text"])
        result.add((directory / "exercise.txt").read_text(encoding="utf-8"))
    return result


class Approval:
    """Reject unknown fields or text at the actual SDK wire boundary; never save the payload."""

    def __init__(self, evidence):
        self.evidence = evidence
        self.excerpts = paragraphs()
        self.current = "unknown"

    def structured(self, value, field=None):
        if isinstance(value, dict):
            for name, item in value.items():
                self.structured(item, name)
        elif isinstance(value, list):
            for item in value:
                self.structured(item, field)
        elif isinstance(value, str):
            valid = value in WORDS or ALIAS.fullmatch(value)
            if field == "text":
                valid = value in self.excerpts
            need(valid, "Unapproved text in " + (field if field in KEYS else "structured evidence"))
        else:
            need(type(value) in {int, float, bool, type(None)}, "Unapproved evidence value")
        need(field is None or field in KEYS, "Unknown evidence field")

    def __call__(self, body):
        messages = body["messages"]
        reverse = {question: index for index, question in QUESTIONS.items()}
        last = messages[-1]
        need(last["role"] == "user" and last["content"] in reverse, "Not an authorized QA question")
        self.current = f"{reverse[last['content']]}:" + ("teaching" if body.get("stream") else "decision")
        try:
            self.check(messages)
        except (OutboundRejected, ValueError) as error:
            self.record("rejected", error.args[0] if isinstance(error, OutboundRejected) else "Invalid JSON")
            raise
        self.record("approved")

    def check(self, messages):
        system, *dialog, _ = messages
        need(system["role"] == "system" and not BLOCK.search(system["content"]), "Unapproved system text")
        if "\n\n{" in system["content"]:
            rules, actor, data = system["content"].split("\n\n", 2)
            need(rules.startswith("你是课程助教，只判断要查什么"), "Unapproved decision rules")
            actor, data = json.loads(actor), json.loads(data)
            need(actor.keys() == {"role", "resources"} and actor["role"] == "student", "Not a QA student")
            self.structured(actor)
            dictionary = data.pop("course_dictionary", {})
            need(isinstance(dictionary, dict) and all(k in CONCEPTS and CONCEPTS[k] == v for k, v in dictionary.items()),
                 "Unapproved knowledge dictionary")
            need(not data.keys() - {"available_tools", "previous_checks", "optional_run_lessons", "experiment_draft"},
                 "Unapproved decision data")
            self.structured(data)
        else:
            need(system["content"].startswith("用中文回答机器视觉课程问题。"), "Unapproved teaching rules")
        if dialog and dialog[-1]["role"] == "user":
            evidence = json.loads(dialog.pop()["content"])
            need(not evidence.keys() - {"course_excerpts", "run_measurements", "run_comparison", "evidence_limits",
                                        "experiment_parameters", "experiment_suggestion"},
                 "Unapproved teaching data (including deployment state)")
            self.structured(evidence)
        need(len(dialog) % 2 == 0, "Unpaired QA history")
        for user, answer in zip(dialog[::2], dialog[1::2]):
            need(user["role"] == "user" and user["content"] in QUESTIONS.values()
                 and answer["role"] == "assistant" and not BLOCK.search(answer["content"]),
                 "Unapproved QA history")
            check_answer(answer["content"])

    def record(self, result, reason=None):
        with (self.evidence / "wire-checks.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"scope": self.current, "result": result, "reason": reason}, ensure_ascii=False) + "\n")

    def decision(self, content):
        try:
            decision = masked_decision(json.loads(content))
        except (TypeError, ValueError):
            decision = "<blank response>" if not content or not content.strip() else "<not valid JSON>"
        with (self.evidence / "decisions.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"scope": self.current, "decision": decision}, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--qa", type=Path, required=True, help="existing p0qa directory; uses only lane46")
    parser.add_argument("--port", type=int, default=19147)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    os.environ.update(PYTHON_DOTENV_DISABLED="1", OPENAI_AGENTS_DISABLE_TRACING="1")
    endpoint, key, model = settings(live=args.live)
    args.evidence.mkdir(parents=True, exist_ok=True)
    guard = Approval(args.evidence)
    budget = Budget(args.evidence / "request-ledger.jsonl", 64, "47-2027-01-02") if args.live else None

    # SSE's local tool calls can run after Flask's request/app context is popped.
    os.environ["FILE_STORAGE_DIR"] = str((args.qa / "46/files-app").resolve(strict=True))
    password = (args.qa / "pg-password").read_text(encoding="utf-8").strip()
    app = create_app({
        "DATABASE_URL": f"postgresql+psycopg://p0qa:{password}@127.0.0.1:15446/p0qa46_app",
        "FILE_STORAGE_DIR": os.environ["FILE_STORAGE_DIR"],
        "JWT_SECRET": (args.qa / "46/jwt").read_text(encoding="utf-8").strip(),
        "ASSISTANT_CHAT_ENABLED": True,
        "ASSISTANT_CHAT_API_ENDPOINT": endpoint,
        "ASSISTANT_CHAT_API_KEY": key,
        "ASSISTANT_CHAT_MODEL": model,
        "ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED": True,
        "ASSISTANT_CHAT_DISCOVERY_ENABLED": True,
        "ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED": False,
        "ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED": True,
        "ASSISTANT_CHAT_MEASUREMENTS_ENABLED": True,
        "ASSISTANT_CHAT_SUMMARY_ENABLED": False,
        "ASSISTANT_API_ENDPOINT": "", "ASSISTANT_API_KEY": "", "ASSISTANT_MODEL": "",
    })
    dist = ROOT / "frontend/dist"
    static = SharedDataMiddleware(app, {"/": str(dist)})
    # Only the presentation files use the SPA fallback; /api always hits the actual Flask factory.
    def site(environ, start):
        if environ["PATH_INFO"].startswith("/api/"):
            return app(environ, start)
        if environ["PATH_INFO"].startswith("/assets/"):
            return static(environ, start)
        return static(dict(environ, PATH_INFO="/index.html"), start)

    def no_send(_request):
        raise OutboundRejected("Preflight completed; no network in preflight mode")

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    transport = import_module(chat_model.DefaultAsyncHttpxClient.__mro__[1].__module__.split(".")[0])
    with guarded_chat(endpoint, budget, lambda: guard.current, guard,
                      transport=None if args.live else transport.MockTransport(no_send), observe_decision=guard.decision):
        print(f"QA {'live' if args.live else 'preflight'}: loopback port {args.port}; budget {budget.used if budget else 0}/64", flush=True)
        run_simple("127.0.0.1", args.port, site, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
