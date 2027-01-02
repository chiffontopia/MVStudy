"""Read only authorized course excerpts, never Q1 (which records a student question)."""

import re

from mvstudy.domains.cases import CatalogError, read_case, read_material
from mvstudy.domains.platform import load_current_actor

from .chat_model import check_teaching_text
from .request_budget import LIMITS, json_text, message_units
from .turns import AssistantError

EXCERPT_BUDGET = LIMITS["course"] - 16  # Reserve the JSON field and evidence envelope.
COLOR_TERMS = re.compile(r"([黑白灰红橙黄绿青蓝紫])(?:色|线|边|点|块|底|像素)")


def selected_cases(raw, identifier):
    if not isinstance(raw, list) or len(raw) > 3 or any(
        not isinstance(item, dict) or item.keys() != {"case_id", "version"}
        or not isinstance(item["case_id"], str) or not identifier.fullmatch(item["case_id"])
        or type(item["version"]) is not int or not 1 <= item["version"] <= 2**31 - 1
        for item in raw
    ) or len({item["case_id"] for item in raw}) != len(raw):
        raise AssistantError("invalid_cases", "请选择最多三个不同的案例及其版本。")
    return raw


def _read_case(session, actor, case_id, version=None):
    try:
        return read_case(session, actor, case_id, version)
    except CatalogError as error:
        if error.status in {401, 403}:
            raise AssistantError("case_access_denied", "没有读取案例的权限。", error.status) from None
        raise AssistantError("case_version_unavailable", "找不到选中的案例版本。", error.status) from None


def read_selected_cases(session, owner_id, cases):
    if not cases:
        return []
    actor = load_current_actor(session, owner_id)
    return [_read_case(session, actor, **case) for case in cases]


def current_cases(session, actor, ids):
    current = {}
    for case_id in dict.fromkeys(ids):
        try:
            item = read_case(session, actor, case_id, None)
        except CatalogError:
            continue
        current[case_id] = {key: item[key] for key in ("case_id", "version", "title")}
    return current


def _words(text):
    # shortcut: literal words and Chinese bigrams for explicitly selected material, extend if lexical coverage is insufficient.
    return set(re.findall(r"[a-z0-9]+", text.lower())) | set(re.findall(r"(?=([一-龯]{2}))", text))


def _passages(material):
    if material.get("format") == "markdown":
        return ((i, part["locator"], part["text"]) for i, part in enumerate(material["sections"], 1))
    if material.get("format") == "text":
        return ((0, "正文", material["text"]),)
    return ()


def collect_case_evidence(session, actor, cases, question, *, recommended=None,
                          remaining=EXCERPT_BUDGET, offset=0, aliases=None):
    terms = _words(question)
    colors = set(COLOR_TERMS.findall(question))
    if "阈值" in question:
        terms.update(("low", "high"))
    excerpts, citations, notices = [], [], []
    main = next(iter(recommended), None) if recommended else None
    for selection in cases:
        recommendation = None
        is_main = selection["case_id"] == main
        if recommended is not None:
            try:
                case = read_case(session, actor, selection["case_id"], None)
            except CatalogError:
                if not citations and not offset and is_main:
                    break
                continue
            if case["version"] != selection["version"]:
                if not citations and not offset and is_main:
                    break
                continue
            recommendation = recommended[selection["case_id"]]
        else:
            case = _read_case(session, actor, **selection)
        matching = []
        readable = missing = False
        for item in case["materials"]:
            # C1 allows staff to read more; the outbound permission does not.
            if item["visibility"] != "course" or item["kind"] not in {"lecture", "exercise"}:
                continue
            if recommendation and item["kind"] != recommendation[2][0]:
                continue
            try:
                material = read_material(session, actor, **selection, material_id=item["material_id"])
            except OSError:
                missing = True
                continue
            if not material["available"]:
                missing = True
                continue
            if material["media_type"].split(";", 1)[0] not in {"text/markdown", "text/plain"}:
                continue
            readable = True
            for index, locator, content in _passages(material):
                score = (2 if locator == recommendation[2][1] else 0) if recommendation else (
                    len(terms & _words(f"{locator} {content}")))
                color_match = recommendation is None and bool(colors.intersection(COLOR_TERMS.findall(content)))
                if score + color_match < 2 or not content.strip():
                    continue
                if color_match:
                    # A relevant section that describes the requested color outranks generic context.
                    score += len(terms)
                try:
                    check_teaching_text(content)
                except AssistantError:
                    continue
                matching.append((score, index, locator, content, item["material_id"]))
        metadata = {**selection, "title": case["title"]}
        for _, index, locator, content, material_id in sorted(matching, key=lambda item: -item[0]):
            excerpt = offset + len(excerpts) + 1
            data = {"excerpt": excerpt, "text": content}
            if aliases:
                data["case"] = aliases[selection["case_id"]]
            size = message_units(json_text(data))
            if size <= remaining:
                remaining -= size
                excerpts.append(data)
                citations.append({**metadata, "material_id": material_id, "locator": locator,
                                  "section": index})
                if recommendation:
                    mode, reason, _ = recommendation
                    citations[-1].update(
                        recommendation="primary" if is_main else "support",
                        recommendation_reason={"用": "流程使用：", "辨": "对照：", "前": "先了解："}.get(mode, "") + reason,
                    )
                break
        else:
            reason = "budget" if matching else "missing" if missing else "no_match" if readable else "no_material"
            notices.append({**metadata, "reason": reason})
        if recommended is not None and not offset and not citations and is_main:
            # Missing main evidence cannot promote an auxiliary or contrast.
            break
    return excerpts, citations, notices
