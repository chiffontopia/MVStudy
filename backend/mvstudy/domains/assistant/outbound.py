"""Private model lineage, never a copy of course, experimental or model input data."""

import hmac
import json

from mvstudy.domains.cases import CatalogError, read_case
from mvstudy.domains.platform import load_current_actor

from .chat_model import configured_chat_model
from .turns import AssistantError


SWITCHES = {
    "course": ("COURSE_EXCERPTS",),
    "discovery": ("COURSE_EXCERPTS", "DISCOVERY"),
    "algorithm": ("ALGORITHM_FACTS",),
    "algorithm_fact": ("ALGORITHM_FACTS",),
    "measurement": ("MEASUREMENTS",),
    "summary": ("SUMMARY",),
}


def experiment_parameters_enabled(config):
    selected = config.get("ASSISTANT_CHAT_EXPERIMENT_PARAMETERS_ENABLED")
    return (config.get("ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED") if selected is None else selected) is True


def _scope_id(config, kind, *fields):
    return hmac.digest(config["JWT_SECRET"].encode(), json.dumps([kind, *fields]).encode(), "sha256").hex()


def destination(config, settings):
    if not isinstance(settings, tuple):
        return "fixed-test-model"
    # An opaque scope ID: endpoint paths can themselves contain credentials.
    return _scope_id(config, "destination", settings[0], settings[2])


def course_source(config, citation):
    return "course", citation["case_id"], _scope_id(config, "material", citation["material_id"])


def lineage(destination_id, sources):
    return {"destination": destination_id, "sources": sorted(sources)}


class OutboundAccess:
    def __init__(self, session, owner_id, config, settings, fresh_courses=()):
        self.session = session
        self.actor = load_current_actor(session, owner_id)
        self.config = config
        self.destination = destination(config, settings)
        self.cases = {}
        self.fresh = {course_source(config, item): item["version"] for item in fresh_courses}

    def _materials(self, case_id, version):
        key = (case_id, version)
        if key not in self.cases:
            try:
                case = read_case(self.session, self.actor, case_id, version)
            except CatalogError:
                self.cases[key] = None
            else:
                self.cases[key] = {
                    _scope_id(self.config, "material", item["material_id"]) for item in case["materials"]
                    if item["visibility"] == "course" and item["kind"] in {"lecture", "exercise"}
                }
        return self.cases[key]

    def __call__(self, lineage):
        if not lineage or lineage["destination"] != self.destination or not self.actor:
            return False
        for kind, case_id, scope_id in lineage["sources"]:
            enabled = experiment_parameters_enabled(self.config) if kind == "experiment" else all(
                self.config.get(f"ASSISTANT_CHAT_{part}_ENABLED") is True for part in SWITCHES[kind])
            if kind == "algorithm":  # Older provenance did not distinguish facts from parameters.
                enabled = enabled and experiment_parameters_enabled(self.config)
            if not enabled:
                return False
            if kind != "summary" and "case.read" not in self.actor["permissions"]:
                return False
            if not case_id:
                continue
            # A student can explicitly reopen an authorized old version this turn.
            # History carries no version snapshot and must match the current course.
            materials = self._materials(case_id, self.fresh.get((kind, case_id, scope_id)))
            if materials is None or scope_id and scope_id not in materials:
                return False
        return True


def authorize_outbound(factory, owner_id, config, testing, settings, sources, *, fresh_courses=()):
    current = configured_chat_model(config, testing)
    with factory() as session:
        if current == settings and OutboundAccess(session, owner_id, config, current, fresh_courses)(
            lineage(destination(config, settings), sources)
        ):
            return
    raise AssistantError("chat_scope_changed", "聊天许可已变更，请重新提问。", 403)
