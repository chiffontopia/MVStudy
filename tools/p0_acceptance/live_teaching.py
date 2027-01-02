"""Ticket 47: serve the real application with a loopback-only, guarded G3 QA process."""

import argparse
import json
import logging
import os
import re
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from werkzeug.middleware.shared_data import SharedDataMiddleware
from werkzeug.serving import run_simple

from mvstudy.app import create_app
from mvstudy.domains.assistant import guided_tools
from mvstudy.domains.assistant.case_discovery import CONCEPTS
from mvstudy.domains.assistant.measurements import outbound_measurement
from mvstudy.domains.assistant.run_comparison import outbound_comparison
from mvstudy.domains.cases.content import split_markdown
from mvstudy.domains.experiments.models import Run
from mvstudy.domains.platform import load_current_actor, read_file

from live_guard import Budget, OutboundRejected, guarded_chat, httpx, settings
from model_check import CASES, LESSONS, check_answer, masked_decision


ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = {i: item if isinstance(item, str) else next(c["question"] for c in CASES if c["id"] == item["case"])
             for i, item in enumerate(json.loads(Path(__file__).with_name("live_questions.json").read_text(
                 encoding="utf-8")), 1)}
RULES = json.loads(Path(__file__).with_name("live_rules.json").read_text(encoding="utf-8"))
PHASE = {text: i for i, text in QUESTIONS.items()}
COURSES = {1: ("canny",), 2: ("canny",), 3: ("canny",), 4: ("canny",), 5: ("canny",),
           6: ("edge", "canny"), 7: ("orb",)}
PARAMETERS = {"low": 50, "high": 150}
PHASE_PARAMS = {2: PARAMETERS, 3: PARAMETERS, 4: {"low": 50, "high": 80}}
DRAFT_RULES = {key: {"type": "integer", "minimum": 0, "maximum": 255, "default": value, "description": name}
               for (key, value), name in zip(PARAMETERS.items(), ("低阈值", "高阈值"))}
LIMITS = {"course_incomplete", "evidence_incomplete", "course_unavailable", "evidence_budget",
          "measurement_not_supported", "decision_unavailable", "decision_rejected", "tools_unavailable", "scope_changed"}
TOOLS = {"read_course", "measure_run", "compare_runs"}
STATUSES = {"available", "partial", "no_evidence", "material_missing"}
BLOCK = re.compile(r"https?://|\b(?:cv-\d\d-[a-z-]+|u-[sta]\d+|[a-f0-9]{24,}|[A-Za-z0-9_-]{80,})\b", re.I)
ALIAS = re.compile(r"(?:case_[1-3]|run_1|pair_1)")


def need(condition, reason):
    if not condition:
        raise OutboundRejected(reason)


def paragraphs(slug):
    directory = LESSONS / slug
    return {part["text"] for part in split_markdown((directory / "lesson.md").read_text(encoding="utf-8"))} | {
        (directory / "exercise.txt").read_text(encoding="utf-8")}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def approved_measurement(high, basis):
    # The independent PNG count in attempt 7 fixes these values; never supply them to G3.
    right, total = (0, 559) if high == 150 else (474, 1033)
    return {"size": {"width": 384, "height": 240},
            "region": {"x": 192, "y": 0, "width": 192, "height": 240},
            "input_basis": basis, "histograms": {}, "metrics": {
                "edge_pixels": {"value": right, "unit": "px"},
                "edge_density": {"value": right / 46080, "unit": "ratio", "denominator": 46080},
                "edge_share": {"value": right / total, "unit": "ratio", "denominator": total},
            }}


class Approval:
    """Reject unknown fields or text at the actual SDK wire boundary; never save the payload."""

    def __init__(self, evidence, factory=None):
        self.evidence = evidence
        self.factory = factory
        self.excerpts = {slug: paragraphs(slug) for slug in ("canny", "edge", "orb")}
        self.current = "unknown"
        self.answers = {i: set() for i in QUESTIONS}
        self.measurements = set()
        self.comparisons = set()
        self.suggestions = set()

    def __call__(self, body):
        messages = body["messages"]
        last = messages[-1]
        need(last["role"] == "user" and last["content"] in PHASE, "Not an authorized QA question")
        phase = PHASE[last["content"]]
        stream = body.get("stream", False)
        self.current = f"{phase}:" + ("teaching" if stream else "decision")
        try:
            self.check(messages, phase, stream)
        except (TypeError, KeyError, ValueError, AttributeError):
            self.record("rejected", "Invalid wire evidence")
            raise OutboundRejected("Invalid wire evidence") from None
        except OutboundRejected as error:
            self.record("rejected", str(error))
            raise
        self.record("approved")

    def check(self, messages, phase, stream):
        system, *dialog, _ = messages
        need(system["role"] == "system" and not BLOCK.search(system["content"]), "Unapproved system text")
        if stream:
            need(system["content"] == RULES["teaching"], "Unapproved teaching rules")
            if dialog and dialog[-1]["role"] == "user":
                self.teaching(json.loads(dialog.pop()["content"]), phase)
        else:
            rules, actor, data = system["content"].split("\n\n", 2)
            self.decision_input(rules, json.loads(actor), json.loads(data), phase)
        need(len(dialog) % 2 == 0, "Unpaired QA history")
        previous = 0
        for user, answer in zip(dialog[::2], dialog[1::2]):
            prior = PHASE.get(user["content"], 0)
            need(user["role"] == "user" and previous < prior < phase <= 5
                 and answer["role"] == "assistant" and answer["content"] in self.answers[prior],
                 "Unapproved QA history")
            previous = prior

    def decision_input(self, rules, actor, data, phase):
        need(actor.keys() == {"role", "resources"} and actor["role"] == "student"
             and isinstance(actor["resources"], list) and all(ALIAS.fullmatch(a) for a in actor["resources"]),
             "Unapproved QA actor")
        dictionary = data.pop("course_dictionary", {})
        fit = isinstance(dictionary, dict) and all(k in CONCEPTS and CONCEPTS[k] == v for k, v in dictionary.items())
        available = data["available_tools"]
        permitted = {"read_course"} | ({2: {"measure_run"}, 3: {"measure_run"}, 4: {"compare_runs"},
                                        5: {"measure_run", "compare_runs"}}.get(phase, set()))
        need(fit and isinstance(available, list) and set(available) <= permitted
             and data.keys() <= {"available_tools", "previous_checks", "optional_run_lessons", "experiment_draft"},
             "Unapproved QA tool data")
        for item in data.get("previous_checks", []):
            need(item.keys() == {"tool", "targets", "status"}
                 and item["tool"] in permitted | {"find_cases"} and item["status"] in STATUSES
                 and isinstance(item["targets"], list) and all(ALIAS.fullmatch(a) for a in item["targets"]),
                 "Unapproved tool status")
        lessons = data.get("optional_run_lessons", [])
        need(lessons in ([], ["case_1"]) and (not lessons or phase in {2, 4, 5}), "Unapproved run lessons")
        expected = RULES["decision"] + (RULES["discovery"] if dictionary else "")
        if "experiment_draft" in data:
            draft = data["experiment_draft"]
            expected += RULES["edit"] if draft else RULES["prepare"]
            need(not draft or (phase in PHASE_PARAMS and draft.keys() - {"focus"} == {"rules", "params"}
                 and canonical(draft["rules"]) == canonical(DRAFT_RULES)
                 and canonical(draft["params"]) == canonical(PHASE_PARAMS[phase])
                 and ("focus" not in draft or draft["focus"] in PARAMETERS)), "Unapproved parameter draft")
        if "compare_runs" in available:
            expected += RULES["compare"] + RULES["region"]
        elif "measure_run" in available:
            expected += RULES["measure"] + RULES["region"]
        if lessons:
            expected += RULES["lessons"]
        need(rules == expected, "Unapproved decision rules")

    def teaching(self, data, phase):
        need(data.keys() <= {"course_excerpts", "run_measurements", "run_comparison", "evidence_limits",
                            "experiment_parameters", "experiment_suggestion"}, "Unapproved teaching data")
        courses = COURSES.get(phase, ())
        for i, part in enumerate(data.get("course_excerpts", []), 1):
            need(i <= len(courses) and part.keys() == {"case", "excerpt", "text"}
                 and part["case"] == f"case_{i}" and type(part["excerpt"]) is int and part["excerpt"] == i
                 and part["text"] in self.excerpts[courses[i - 1]], "Unapproved QA passage")
        need(set(data.get("evidence_limits", [])) <= LIMITS, "Unapproved evidence limits")
        if "experiment_parameters" in data:
            need(phase in PHASE_PARAMS and canonical(data["experiment_parameters"]) == canonical(PHASE_PARAMS[phase]),
                 "Unapproved teaching parameters")
        if "experiment_suggestion" in data:
            need(phase == 3 and canonical(data["experiment_suggestion"]) in self.suggestions,
                 "Unapproved teaching suggestion")
        if "run_measurements" in data:
            item, = data["run_measurements"]
            need(phase == 2 and canonical(item) in self.measurements, "Unapproved measured evidence")
        if "run_comparison" in data:
            need(phase == 4 and canonical(data["run_comparison"]) in self.comparisons, "Unapproved compared evidence")

    def verified_sample(self, item, high):
        with self.factory() as session:
            row = session.get(Run, item["run_id"])
            need(row is not None and (row.owner_id, row.case_id, row.version, row.algorithm_id, row.algorithm_version,
                                      row.status) == ("u-s01", "cv-11-canny", 1, "canny", "1", "succeeded")
                 and canonical(row.params) == canonical({"low": 50, "high": high})
                 and any(output.file_id == item["source"]["file_id"] for output in row.outputs),
                 "Not an approved QA Canny run")
            actual = read_file(session, load_current_actor(session, row.owner_id), row.input_file_id)
            need(actual is not None and actual[1] == (LESSONS / "canny/sample.png").read_bytes(),
                 "Not the approved QA sample")

    def measurement(self, item):
        self.verified_sample(item, 150)
        output = outbound_measurement(item)
        need(output["input_basis"] in {"receipt_missing", "verified"}
             and canonical(output) == canonical(approved_measurement(150, output["input_basis"])),
             "Not an approved right-half measurement")
        self.measurements.add(canonical(output))
        return output

    def comparison(self, data):
        a, b = data["items"]
        self.verified_sample(a, 150)
        self.verified_sample(b, 80)
        output = outbound_comparison(data)
        expected = {"items": [approved_measurement(high, "verified") for high in (150, 80)],
                    "comparison": {"scope": "binary_mask", "metrics": {
                        key: {"value": value, "unit": "px"} for key, value in
                        (("added_pixels", 474), ("removed_pixels", 0), ("net_pixels", 474))},
                        "attribution": {"kind": "single_parameter", "parameter": "high", "direction": "decreased"}}}
        need(canonical(output) == canonical(expected), "Not an approved right-half comparison")
        self.comparisons.add(canonical(output))
        return output

    def answer(self, content):
        if content and not BLOCK.search(content):
            check_answer(content)
            self.answers[int(self.current.split(":")[0])].add(content)

    def record(self, result, reason=None):
        with (self.evidence / "wire-checks.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"scope": self.current, "result": result, "reason": reason}, ensure_ascii=False) + "\n")

    def decision(self, content):
        try:
            parsed = json.loads(content)
            if self.current == "3:decision" and isinstance(parsed, dict):
                proposal = parsed.get("experiment")
                if isinstance(proposal, dict) and isinstance(params := proposal.get("params"), dict):
                    if (params.keys() == {"high"} and type(params["high"]) is int and 50 < params["high"] < 150):
                        self.suggestions.add(canonical(params))
            decision = masked_decision(parsed)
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
    guard = Approval(args.evidence, app.extensions["session_factory"])
    archive = ROOT / "docs/live-teaching-47/request-ledger.jsonl"
    meter = Budget(args.evidence / "request-ledger.jsonl", 64, "47-2027-01-02", archive=archive) if args.live else nullcontext()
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
    with meter as budget, patch.object(guided_tools, "outbound_measurement", guard.measurement), \
            patch.object(guided_tools, "outbound_comparison", guard.comparison), \
            guarded_chat(endpoint, budget, lambda: guard.current, guard,
                         transport=None if args.live else httpx.MockTransport(no_send),
                         observe_decision=guard.decision, observe_answer=guard.answer):
        print(f"QA {'live' if args.live else 'preflight'}: loopback port {args.port}; budget {budget.used if budget else 0}/64", flush=True)
        run_simple("127.0.0.1", args.port, site, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
