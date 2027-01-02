"""A chat request owns one persisted turn and yields its progress independently of HTTP."""

import asyncio
import logging
from contextlib import aclosing
from functools import partial
from time import monotonic

from mvstudy.domains.cases import CatalogError
from mvstudy.domains.experiments import RunError

from .chat_model import configured_chat_model, generate_answer
from .chat_store import TURN_TIMEOUT, accept_turn, append_delta, finish_turn, learning_window, turn_status
from .experiment_draft import case_of, draft_scope
from .guided_tools import GuidedEvidence, guided_turn
from .learning_context import conversation_input, refresh_summary
from .measurements import run_evidence_scope
from .outbound import authorize_outbound, course_source, destination, experiment_parameters_enabled, lineage
from .request_budget import LIMITS, mapping_message
from .turns import AssistantError


log = logging.getLogger(__name__)


def start_chat(factory, config, testing, actor, conversation_id, turn_id, question, cases, draft, targets):
    owner_id = actor["user_id"]
    excerpts_enabled = config.get("ASSISTANT_CHAT_COURSE_EXCERPTS_ENABLED") is True
    discovery_enabled = config.get("ASSISTANT_CHAT_DISCOVERY_ENABLED") is True
    algorithms_enabled = config.get("ASSISTANT_CHAT_ALGORITHM_FACTS_ENABLED") is True
    parameters_enabled = experiment_parameters_enabled(config)
    measurements_enabled = (config.get("ASSISTANT_CHAT_MEASUREMENTS_ENABLED") is True
                            and "case.read" in actor["permissions"])
    deadline = monotonic() + TURN_TIMEOUT
    scope = None
    teaching_cases = cases
    direct_draft = draft is not None and "revision" not in draft
    if draft is not None and (direct_draft or parameters_enabled):
        if direct_draft and cases and cases != [case_of(draft)]:
            raise AssistantError("invalid_params", "请选择一个实验案例。")
        teaching_cases = cases or [case_of(draft)]
        try:
            scope = draft_scope(factory, owner_id, draft, deadline)
        except (CatalogError, RunError) as error:
            raise AssistantError(error.code, str(error), error.status) from error
    run_scope = run_evidence_scope(factory, owner_id, config["JWT_SECRET"], conversation_id,
                                   targets, measurements_enabled and not direct_draft, deadline, question)
    conversation_id, message_id, settings = accept_turn(
        factory, owner_id, conversation_id, turn_id, question,
        lambda: None if direct_draft else configured_chat_model(config, testing), cases=cases,
    )

    def stream():
        evidence = GuidedEvidence()
        failure = ("chat_failed", "回答未完成，可以继续提问。")
        destination_id = destination(config, settings)
        authorize = partial(authorize_outbound, factory, owner_id, config, testing, settings)

        async def answer():
            if direct_draft:
                evidence.experiment = scope
                return
            context = learning_window(factory, owner_id, conversation_id, config, settings)
            summary, summary_sources = await refresh_summary(
                factory, owner_id, conversation_id, message_id, context, settings, deadline, destination_id, authorize,
            )
            if turn_status(factory, message_id) != "streaming":
                return
            inputs, sources, counts = conversation_input(summary, summary_sources, context.recent, question)
            if (run_scope or (teaching_cases and (excerpts_enabled or algorithms_enabled or parameters_enabled))
                    or (not teaching_cases and discovery_enabled and excerpts_enabled)):
                async with aclosing(guided_turn(
                    factory, owner_id, settings, summary, summary_sources, context.recent, question, teaching_cases, deadline,
                    lambda: turn_status(factory, message_id) == "streaming", evidence,
                    discovery_enabled=discovery_enabled, excerpts_enabled=excerpts_enabled,
                    algorithms_enabled=algorithms_enabled, parameters_enabled=parameters_enabled,
                    authorize=authorize, draft=scope, run_scope=run_scope,
                )) as progress:
                    async for name, payload in progress:
                        yield name, payload
                        if name == "message.delta":  # Local clarification; no final model call.
                            return
            if turn_status(factory, message_id) != "streaming":
                return
            facts = evidence.for_teaching()
            if scope and "params" in scope:
                facts["experiment_parameters"] = scope["params"]
                evidence.sources.add(("experiment", draft["case_id"], ""))
                proposed = evidence.experiment or {}
                if "params" in proposed:
                    facts["experiment_suggestion"] = proposed["params"]
            if facts:
                course = {"course_excerpts": facts.pop("course_excerpts")} if "course_excerpts" in facts else {}
                evidence_limits = facts.pop("evidence_limits", [])
                payload, costs = mapping_message("user", [
                    ("course", course), ("experiment", facts),
                    ("rules", {"evidence_limits": evidence_limits} if evidence_limits else {}),
                ])
                if costs.get("experiment", 0) > LIMITS["experiment"] and "algorithm_facts" in facts:
                    # Keep the directly observed outputs/current parameters before optional A1 display names.
                    facts.pop("algorithm_facts")
                    evidence.issues.add("evidence_budget")
                    payload, costs = mapping_message("user", [
                        ("course", course), ("experiment", facts), ("rules", {"evidence_limits": sorted(evidence.issues)}),
                    ])
                inputs.insert(-1, payload)
                counts.update(costs)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            evidence.sources.update(sources)
            evidence.sources.update(course_source(config, item) for item in evidence.citations)
            authorize(evidence.sources, fresh_courses=evidence.citations)
            async with aclosing(generate_answer(settings, inputs, counts, remaining)) as deltas:
                async for delta in deltas:
                    yield "message.delta", {"text": delta}

        try:
            yield "turn.started", {}
            status = turn_status(factory, message_id)
            if status == "streaming":
                with asyncio.Runner() as runner:
                    deltas = answer()
                    pending = None
                    try:
                        while status == "streaming":
                            if pending is None:
                                pending = runner.get_loop().create_task(anext(deltas))
                            remaining = deadline - monotonic()
                            if remaining <= 0:
                                raise TimeoutError
                            ready, _ = runner.run(asyncio.wait({pending}, timeout=min(1, remaining)))
                            if not ready:
                                status = turn_status(factory, message_id)
                                if status == "streaming":
                                    yield None, {}
                                continue
                            try:
                                name, payload = pending.result()
                            except StopAsyncIteration:
                                status = finish_turn(factory, message_id,
                                                     "completed" if monotonic() < deadline else "failed",
                                                     knowledge_ids=evidence.knowledge_ids,
                                                     provenance=None if direct_draft else lineage(destination_id, evidence.sources),
                                                     draft_case_id=(evidence.experiment.get("case", draft) or {}).get("case_id")
                                                     if evidence.experiment else None)
                                break
                            finally:
                                pending = None
                            if monotonic() >= deadline:
                                raise TimeoutError
                            if name == "message.delta" and not append_delta(factory, message_id, payload["text"]):
                                status = turn_status(factory, message_id)
                                break
                            yield name, payload
                    finally:
                        runner.run(close_deltas(deltas, pending))
        except GeneratorExit:
            try:
                finish_turn(factory, message_id, "stopped")
            except AssistantError:
                pass  # If persistence is unavailable G2 recovers the abandoned turn on the next request.
            raise
        except TimeoutError:
            failure = ("chat_timeout", "回答超时，可以继续提问。")
            status = finish_turn(factory, message_id, "failed")
        except AssistantError as error:
            failure = (error.code, str(error))
            status = finish_turn(factory, message_id, "failed")
        except Exception as error:
            # Provider errors can contain request text, auth headers or URLs.
            log.warning("聊天生成失败 (%s)", type(error).__name__)
            status = finish_turn(factory, message_id, "failed")
        if status in {"completed", "stopped"}:
            if status == "completed":
                if evidence.experiment:
                    yield "action.required", {"kind": "experiment_draft", **evidence.experiment}
                for citation in evidence.citations:
                    yield "citation", citation
            payload = {"status": status}
            if status == "completed":
                if evidence.notices:
                    payload["case_evidence"] = evidence.notices
                if evidence.issues:
                    payload["evidence_limits"] = sorted(evidence.issues)
            yield "turn.completed", payload
        else:
            code, message = failure if status else ("turn_unavailable", "会话已删除。")
            yield "turn.failed", {"code": code, "message": message}

    return conversation_id, message_id, stream()


async def close_deltas(deltas, pending):
    if pending is not None:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
    await deltas.aclose()
