"""G3 decision batches: the model proposes; the server resolves and runs read-only tools."""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from time import monotonic

from agents import Agent, ModelSettings, RunConfig, Runner

from mvstudy.domains.cases import CatalogError, read_case
from mvstudy.domains.experiments import RunError, catalog
from mvstudy.domains.platform import load_current_actor

from .case_discovery import (
    DISCOVERY_RULES, clarification, discovery_dictionary, discovery_scope, recommend_cases, validate_mapping,
)
from .case_evidence import EXCERPT_BUDGET, collect_case_evidence
from .chat_model import chat_model
from .events import failure_kind, limit_wait, publish_pending, stage_event
from .learning_context import decision_input
from .experiment_draft import draft_decision
from .measurements import COURSE_HINTS, HALVES, measure_run, named_halves, outbound_measurement, region_input, resolve_run
from .run_comparison import compare_runs, outbound_comparison
from .request_budget import json_text, mapping_message, message_units, usage
from .turns import AssistantError


log = logging.getLogger(__name__)
MAX_CALLS = 6
RUN_TOOLS = {"measure_run": "run_1", "compare_runs": "pair_1"}
RULES = (
    "你是课程助教，只判断要查什么，不写答案。当前用户消息是问题，历史及补查状态只供参考。"
    "返回 JSON 对象，键严格为 mapping、needs、calls。"
    '例如无需查证时是 {"mapping":null,"needs":[],"calls":[]}。'
    "needs 是回答该问题需要的工具名数组，只选本轮提供的工具；calls 是准备立即调用的数组，"
    "每项只有 tool 和 target（一个案例别名或 recommended）。可以在同一批组合工具。"
    "只有词典不可用或问题无需匹配课程时，普通概念题才可返回 mapping:null、needs:[]、calls:[]。"
    "若有指定案例，优先用提供的 case_1 等别名，mapping 为 null。"
    "无指定案例且有词典时，mapping 可为词典映射对象；其余时候为 null。"
    "有具体知识点时，recommended 表示当前映射的推荐案例；只在首次有映射时可用。"
    "若 mapping 表示需要澄清，needs 与 calls 必须是空数组；不要先猜课程或查工具。"
    "尽量一次查全：read_course 读取讲义，list_algorithms 查绑定且已部署的算法。"
    "首次按实际所需设置 needs，未列出的工具不得调用。只有新证据已取得而仍缺其余所需证据，"
    "才有一次补查；补查时 mapping 必为 null，只用补查提供的别名、缺项及未尝试的组合。"
    "JSON 中不要添加键，只有明确获准时才能加 experiment；不要用 Markdown 包裹 JSON。"
    "不要重复同一工具和对象。禁止写操作、执行脚本、猜对象编号或泄露私有资料。"
)


@dataclass
class GuidedEvidence:
    excerpts: list = field(default_factory=list)
    citations: list = field(default_factory=list)
    notices: list = field(default_factory=list)
    algorithms: list = field(default_factory=list)
    knowledge_ids: list = field(default_factory=list)
    issues: set = field(default_factory=set)
    experiment: dict | None = None
    measurements: list = field(default_factory=list)
    comparison: dict | None = None
    sources: set = field(default_factory=set)

    def for_teaching(self):
        facts = {}
        if self.excerpts:
            facts["course_excerpts"] = self.excerpts
        if self.algorithms:
            facts["algorithm_facts"] = self.algorithms
        if self.measurements:
            facts["run_measurements"] = self.measurements
        if self.comparison:
            facts["run_comparison"] = self.comparison
        if self.issues:
            facts["evidence_limits"] = sorted(self.issues)
        return facts


class InvalidDecision(ValueError):
    pass


def _unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise InvalidDecision("Duplicate decision fields")
    return result


async def _decide(settings, inputs, counts, offered, dictionary, outcomes, deadline, draft, run_lessons):
    rules = {"available_tools": sorted(offered)}
    if outcomes:
        rules["previous_checks"] = outcomes
    if run_lessons:
        rules["optional_run_lessons"] = run_lessons
    mapping, costs = mapping_message("developer", [
        ("rules", rules),
        ("dictionary", {"course_dictionary": dictionary} if dictionary else {}),
        ("experiment", {"experiment_draft": {key: value for key, value in draft.items() if key != "revision"}}
         if draft is not None else {}),
    ])
    counts["rules"] += costs.pop("rules")
    counts.update(costs)
    inputs = [inputs[0], mapping, *inputs[1:]]
    limit = min(12, deadline - monotonic())
    if limit <= 0:
        raise TimeoutError
    async with asyncio.timeout(limit), chat_model(settings, limit) as model:
        experiment_rules = (
            " 如当前请求是假设性地调整已有参数，只建议可试的值。experiment 对象使用 mode 和 params 两个键。"
            "mode 用 suggest，仅明确请求编辑时用 apply；params 是只含修改字段的新值的 JSON 对象。"
            "只用所提供的参数字段和值域，不改未提及的参数。"
            if draft else
            ' 如学生请求准备新方案，可添加 "experiment":{"mode":"prepare","target":"case_1"}；'
            "同一轮映射时 target 只能用 recommended；不请求准备则省略 experiment。" if draft is not None else ""
        )
        measurement_rules = (
            ("仅当用户要求对比已有运行时，使用 compare_runs，target 固定 pair_1；以 A 为基准比较 B。"
             if "compare_runs" in offered else
             "仅当用户要求解读已有产物、数像素、看分布或指定区域时，使用 measure_run，target 固定 run_1。") +
            "运行工具可省略 region（全图），也可传 left_half、right_half、top_half、bottom_half，"
            "或整数 {x,y,width,height}（左上原点、半开区域）。最多同一运行一个区域，"
            "只按学生指定的范围查，不猜阈值、像素数或输入。不把历史答案当新的测量。"
            if offered.intersection(RUN_TOOLS) else ""
        )
        lesson_rules = (" optional_run_lessons 按运行顺序列出对应讲义别名，不是学生指定案例。"
                        "讨论这些运行时可直接用对应讲义；新话题按课程词典映射，也可不查。" if run_lessons else "")
        instructions = RULES + (DISCOVERY_RULES if dictionary else "") + experiment_rules + measurement_rules + lesson_rules
        usage("decision", instructions, inputs, counts, 550)
        agent = Agent(name="课程助教决策", model=model, instructions=instructions,
                      model_settings=ModelSettings(max_tokens=550, tool_choice="none"))
        result = await Runner.run(agent, inputs, max_turns=1, run_config=RunConfig(tracing_disabled=True))
    return json.loads(result.final_output, object_pairs_hook=_unique_object)


def _aliases(cases):
    return {f"case_{i}": case for i, case in enumerate(cases, 1)}


def _batch(data, dictionary, scope, aliases, offered, seen, count):
    """Resolve an entire proposal without calling any tool."""
    if not isinstance(data, dict) or data.keys() - {"experiment"} != {"mapping", "needs", "calls"}:
        raise ValueError("Invalid decision payload")
    mapped = data["mapping"]
    if mapped is not None:
        if not dictionary:
            raise ValueError("Mapping is not available")
        kind, primary, related, prerequisite = validate_mapping(mapped, dictionary)
    else:
        kind, primary, related, prerequisite = "none", None, [], None
    needs, calls = data["needs"], data["calls"]
    if (not isinstance(needs, list) or any(not isinstance(name, str) or name not in offered for name in needs)
            or len(set(needs)) != len(needs) or not isinstance(calls, list) or len(calls) > 2 * MAX_CALLS
            or (kind == "clarify" and (needs or calls))):
        raise ValueError("Invalid evidence request")

    recommended = None
    if primary:
        cases, recommended = recommend_cases(scope, kind, primary, related, prerequisite)
        aliases = _aliases(cases)
    # The raw request must refer only to resources already advertised, or the
    # group resolved from this same validated mapping; names cannot mint objects.
    batch = []
    planned = set(seen)
    measurement = None
    measurement_seen = False
    for entry in calls:
        if not isinstance(entry, dict) or not {"tool", "target"} <= entry.keys() or entry["tool"] not in needs:
            raise ValueError("Unknown tool or arguments")
        tool, target = entry["tool"], entry["target"]
        if tool in RUN_TOOLS:
            if target != RUN_TOOLS[tool] or entry.keys() - {"tool", "target", "region"}:
                raise ValueError("Invalid run alias or arguments")
            region = entry.get("region")
            if "region" in entry and region not in HALVES:
                try:
                    region = region_input(region)
                except AssistantError:
                    raise ValueError("Invalid measurement region") from None
            if measurement_seen and region != measurement:
                raise ValueError("Conflicting measurement regions")
            measurement, measurement_seen = region, True
            key = (tool, target)
            if key not in planned:
                batch.append((tool, (key,)))
                planned.add(key)
            continue
        if entry.keys() != {"tool", "target"}:
            raise ValueError("Unknown tool arguments")
        if not isinstance(target, str) or not (
            (primary and target == "recommended") or (not primary and target in aliases)
        ):
            raise ValueError("Unrecognized resource alias")
        choices = tuple((tool, alias) for alias in (tuple(aliases) if target == "recommended" else (target,))
                        if (tool, alias) not in planned)
        if not choices:
            continue
        planned.update(choices)
        # A grouped C1 read shares one evidence budget. A1 is case/version-specific.
        if tool == "read_course":
            batch.append((tool, choices))
        else:
            batch.extend((tool, (key,)) for key in choices)
    if set(needs) - RUN_TOOLS.keys() and not aliases and not primary:
        raise ValueError("No authorized object for requested evidence")
    if recommended and "read_course" in offered and "read_course" not in needs:
        # A validated course recommendation needs its approved evidence, even when the model only mapped it.
        batch.append(("read_course", tuple(("read_course", alias) for alias in aliases)))
        needs = [*needs, "read_course"]
    if count + len(batch) + bool(primary) > MAX_CALLS:
        raise ValueError("Tool budget exceeded")
    return (kind, primary, related), set(needs), batch, aliases, recommended, measurement


def _read_actor(factory, owner_id):
    with factory() as session:
        actor = load_current_actor(session, owner_id)
    return actor if actor and "case.read" in actor["permissions"] else None


def _checked_cases(session, actor, selections, automatic):
    for selection in selections:
        case = read_case(session, actor, selection["case_id"], None if automatic else selection["version"])
        if case["version"] != selection["version"]:
            raise CatalogError("not_found", "案例版本已变更。", 404)


def _operation(factory, owner_id, tool, selections, question, recommended, evidence, deadline, run_scope, region, knowledge_ids):
    tool_deadline = min(deadline, monotonic() + 4)
    with factory() as session:
        limit_wait(session, tool_deadline)
        actor = load_current_actor(session, owner_id)
        cases = [case for _, case in selections]
        _checked_cases(session, actor, cases, recommended is not None)
        recording = False

        def record(result=None):
            nonlocal recording
            if monotonic() >= tool_deadline:
                raise TimeoutError
            recording = True
            stage_event(session, tool, actor, {}, result if result is not None else {})
            session.commit()

        try:
            if tool == "find_cases":
                record()
                if not cases:
                    evidence.issues.add("course_incomplete")
                return "available" if cases else "no_evidence", None
            if tool == "read_course":
                remaining = EXCERPT_BUDGET - sum(message_units(json_text(e)) for e in evidence.excerpts)
                aliases = {case["case_id"]: alias for alias, case in selections}
                query = question
                if run_scope:
                    query += " " + " ".join(COURSE_HINTS.get(case["case_id"], "") for case in run_scope.cases
                                            if case["case_id"] in aliases)
                excerpts, citations, notices = collect_case_evidence(
                    session, actor, cases, query, recommended=recommended,
                    remaining=remaining, offset=len(evidence.excerpts), aliases=aliases,
                )
                missing = any(item["reason"] == "missing" for item in notices)
                status = ("partial" if notices else "available") if excerpts else (
                    "material_missing" if missing else "no_evidence")
                record()
                evidence.excerpts.extend(excerpts)
                evidence.citations.extend(citations)
                evidence.notices.extend(notices)
                if status != "available":
                    evidence.issues.add("course_unavailable" if missing else "course_incomplete")
                if excerpts and knowledge_ids:
                    evidence.knowledge_ids = knowledge_ids
                return status, None
            if tool == "list_algorithms":
                (alias, selection), = selections
                catalog_result = catalog(session, actor, **selection)
                # A1 says registered and deployed, not that a worker is online.
                names = [item["name"] for item in catalog_result["items"]]
                status = "available" if names else "not_deployed" if catalog_result.get("unavailable") else "no_evidence"
                record()
                evidence.algorithms.append({"case": alias, "status": status, "names": names})
                evidence.sources.add(("algorithm_fact", selection["case_id"], ""))
                return status, None
            if tool == "measure_run":
                run, selection = resolve_run(session, actor, run_scope.secret, run_scope.conversation_id, run_scope.targets[0])
                data = measure_run(session, actor, run, selection, region=region)
                if not (data["metrics"] or data["histograms"]):
                    record({"run_id": data["run_id"]})
                    evidence.issues.add("measurement_not_supported")
                    return "no_evidence", None
                outbound = outbound_measurement(data)
                record({"run_id": data["run_id"]})
                evidence.measurements.append(outbound)
                evidence.sources.add(("measurement", data["source"]["case_id"], ""))
                return "available", {"kind": "run_measurement", "measurement": data}
            if tool == "compare_runs":
                data = compare_runs(session, actor, run_scope.secret, run_scope.conversation_id, run_scope.targets, region=region)
                outbound = outbound_comparison(data)
                status = "partial" if data["comparison"]["scope"] == "output_only" else "available"
                record()
                evidence.comparison = outbound
                evidence.sources.update(("measurement", item["source"]["case_id"], "") for item in data["items"])
                return status, {"kind": "run_comparison", "comparison": data}
            raise ValueError("Unrecognized read-only tool")
        except Exception:
            if recording:
                raise
            session.rollback()
            limit_wait(session, min(monotonic() + 1, deadline))
            stage_event(session, tool, actor, {}, None)
            session.commit()
            raise


async def guided_turn(factory, owner_id, settings, summary, summary_sources, recent, question, cases, deadline, active, evidence,
                      *, discovery_enabled, excerpts_enabled, algorithms_enabled, parameters_enabled, authorize,
                      draft=None, run_scope=None):
    """Yield only verified progress or a local clarification; evidence is ready for teaching after exit."""
    dictionary, scope = {}, {}
    try:
        if not cases and discovery_enabled and excerpts_enabled:
            role, scope = discovery_scope(factory, owner_id, deadline=deadline)
            dictionary = discovery_dictionary(scope)
        else:
            actor = _read_actor(factory, owner_id)
            if not actor:
                raise AssistantError("case_access_denied", "没有读取案例的权限。", 403)
            role = actor["role_id"]
    except AssistantError:
        raise
    except Exception as error:
        log.warning("课程工具范围未确认 (%s)", failure_kind(error))
        evidence.issues.add("tools_unavailable")
        return
    if not (dictionary or cases or run_scope):
        return
    optional_lessons = run_scope.cases if run_scope and not cases else ()
    aliases = _aliases(cases or optional_lessons)
    offered = set()
    if excerpts_enabled:
        offered.add("read_course")
    if algorithms_enabled:
        offered.add("list_algorithms")
    if run_scope:
        offered.add(run_scope.tool)
    seen, outcomes = set(), []
    count = 0
    recommended = None
    knowledge_ids = []
    direct = bool(cases and excerpts_enabled and not algorithms_enabled and draft is None and not run_scope)
    if run_scope and run_scope.comparison and len(run_scope.targets) != 2:
        message = "要对比哪两次？请在同一会话的实验卡片上选择 A（基准）和 B。"
        yield "action.required", {"kind": "needs_input", "message": message}
        yield "message.delta", {"text": message}
        return
    try:
        for slot in range(1 if direct else 2):
            if not active():
                return
            region = None
            if direct:
                kind, primary, related, chosen = "none", None, [], None
                needs = {"read_course"}
                batch = [("read_course", tuple(("read_course", alias) for alias in aliases))]
            else:
                try:
                    resources = [*aliases, *([run_scope.alias] if run_scope else [])]
                    inputs, sources, counts = decision_input(summary, summary_sources, recent, question, role=role, aliases=resources)
                    if dictionary:
                        sources.update(("discovery", case, "") for case in scope)
                    if optional_lessons and slot == 0:
                        sources.update(("measurement", case["case_id"], "") for case in optional_lessons)
                    if draft is not None and slot == 0:
                        sources.update(("experiment", case["case_id"], "") for case in cases)
                    authorize(sources)
                    data = await _decide(settings, inputs, counts, offered,
                                         dictionary, outcomes, deadline, (draft or {}) if parameters_enabled and slot == 0 else None,
                                         list(aliases) if optional_lessons and slot == 0 else None)
                except AssistantError:
                    raise
                except (json.JSONDecodeError, InvalidDecision):
                    evidence.issues.add("decision_rejected")
                    return
                except Exception as error:
                    log.warning("课程工具决策未完成 (%s)", type(error).__name__)
                    evidence.issues.add("decision_unavailable")
                    return
                try:
                    (kind, primary, related), needs, batch, aliases, chosen, region = _batch(
                        data, dictionary, scope, aliases, offered, seen, count,
                    )
                    if "experiment" in data:
                        if not parameters_enabled or slot or kind == "clarify":
                            raise ValueError("Experiment proposal unavailable")
                        proposed = draft_decision(data["experiment"], aliases, bool(primary), draft, question)
                except (TypeError, ValueError):
                    evidence.issues.add("decision_rejected")
                    return
                if primary or kind == "clarify" or batch or "experiment" in data:
                    evidence.sources.update(sources)
            if kind == "clarify":
                message = clarification(related)
                yield "action.required", {"kind": "needs_input", "message": message}
                yield "message.delta", {"text": message}
                return
            if any(tool in RUN_TOOLS for tool, _ in batch):
                requested = named_halves(question)
                if len(requested) > 1:
                    message = "想先核对哪个半区？一次只测量一个区域。"
                    yield "action.required", {"kind": "needs_input", "message": message}
                    yield "message.delta", {"text": message}
                    return
                if region is None:
                    region = next(iter(requested), None)
            if any(tool == "measure_run" for tool, _ in batch) and not run_scope.targets:
                message = "这个会话有多次运行。请在要查看的实验卡片上点「分析结果」。"
                yield "action.required", {"kind": "needs_input", "message": message}
                yield "message.delta", {"text": message}
                return
            if not direct and "experiment" in data:
                evidence.experiment = proposed
            if primary:
                recommended = chosen
                knowledge_ids = [primary, *related]
                batch.insert(0, ("find_cases", tuple(("find_cases", alias) for alias in aliases)))
            if not batch:
                if needs or slot:
                    evidence.issues.add("evidence_incomplete")
                break

            # Recheck every object before the first operation, and again locally
            # at execution; a selected stale/forbidden object rejects the batch.
            try:
                with factory() as session:
                    limit_wait(session, deadline)
                    actor = load_current_actor(session, owner_id)
                    targets = {alias: aliases[alias] for tool, keys in batch if tool not in RUN_TOOLS for _, alias in keys}
                    _checked_cases(session, actor, targets.values(), recommended is not None)
                    if any(tool in RUN_TOOLS for tool, _ in batch):
                        for target in run_scope.targets:
                            run, _ = resolve_run(session, actor, run_scope.secret, run_scope.conversation_id, target)
                            if run_scope.comparison and run["status"] != "succeeded":
                                raise AssistantError("run_not_succeeded", "对比需要两项已成功的运行。", 409)
            except (AssistantError, CatalogError, RunError) as error:
                if direct:
                    if error.status in {401, 403}:
                        raise AssistantError("case_access_denied", "没有读取案例的权限。", error.status) from None
                    raise AssistantError("case_version_unavailable", "找不到选中的案例版本。", error.status) from None
                if run_scope and run_scope.comparison:
                    message = ("对比需要两项已成功的运行。可先单独查看已完成项。" if error.status == 409
                               else "无法访问所选的两项结果。可尝试单独查看。")
                    yield "action.required", {"kind": "needs_input", "message": message}
                    yield "message.delta", {"text": message}
                    return
                evidence.issues.add("scope_changed")
                return
            except Exception as error:
                log.warning("课程工具范围未确认 (%s)", failure_kind(error))
                evidence.issues.add("tools_unavailable")
                return

            for tool, keys in batch:
                if not active():
                    return
                count += 1
                seen.update(keys)
                payload = {"call_id": f"tool_{count}", "tool": tool}
                yield "tool.started", payload
                # No I/O is done for a call if the turn stopped while its start
                # frame was in flight.
                if not active():
                    return
                try:
                    status, artifact = _operation(
                        factory, owner_id, tool, [] if tool in RUN_TOOLS else [(alias, aliases[alias]) for _, alias in keys],
                        question, recommended, evidence, deadline, run_scope, region, knowledge_ids,
                    )
                    if artifact:
                        yield "artifact.created", artifact
                except (AssistantError, CatalogError, RunError) as error:
                    status = "scope_changed" if error.status in {401, 403, 404} else "service_unavailable"
                except Exception as error:
                    log.warning("课程工具未完成 (%s)", failure_kind(error))
                    status = "service_unavailable"
                if status in {"scope_changed", "service_unavailable"}:
                    evidence.issues.add(status)
                    yield "tool.failed", {**payload, "code": status}
                    if tool == "compare_runs":
                        message = "至少一项实验结果无法读取。可尝试单独查看。"
                        yield "action.required", {"kind": "needs_input", "message": message}
                        yield "message.delta", {"text": message}
                        return
                else:
                    yield "tool.completed", {**payload, "status": status}
                outcomes.append({"tool": tool, "targets": [alias for _, alias in keys], "status": status})

            # Decision two can fill only a real gap, not retry a failed or
            # answered operation. No new course/algorithm fact means stop.
            offered = {tool for tool in needs if any((tool, alias) not in seen
                       for alias in ([RUN_TOOLS[tool]] if tool in RUN_TOOLS else aliases))}
            if not offered or not (evidence.comparison or evidence.measurements or evidence.excerpts
                                   or any(f["names"] for f in evidence.algorithms)) or count >= MAX_CALLS:
                if offered:
                    evidence.issues.add("evidence_incomplete")
                break
            dictionary = {}
        if any(tool == "read_course" for tool, _ in seen) and not evidence.excerpts:
            evidence.issues.add("course_incomplete")
    finally:
        if count:
            publish_pending(factory, deadline)
