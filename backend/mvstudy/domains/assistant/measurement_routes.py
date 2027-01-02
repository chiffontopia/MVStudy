"""The private local G5 API serves one measurement or an ordered A/B comparison."""

from time import monotonic

from flask import current_app, jsonify, request
from sqlalchemy.exc import DBAPIError

from mvstudy.domains.cases import CatalogError
from mvstudy.domains.experiments import RunError, require_access
from mvstudy.domains.platform import load_current_actor

from .events import limit_wait
from .experiment_draft import TOKEN
from .measurements import OPERATIONS, measure_run, region_input, resolve_run, run_targets, unavailable
from .run_comparison import compare_runs
from .turns import AssistantError


def register_measurements(api, actor_provider):
    @api.post("/assistant/measurements")
    def measurements():
        body = request.get_json(silent=True)
        if (not isinstance(body, dict) or body.keys() - {"conversation_id", "targets", "region", "operations"}
                or not isinstance(body.get("conversation_id"), str) or not TOKEN.fullmatch(body["conversation_id"])):
            raise AssistantError("invalid_params", "请提供会话编号和要测量的运行。")
        targets = run_targets(body.get("targets"), minimum=1)
        region = region_input(body["region"]) if "region" in body else None
        operations = body.get("operations", list(OPERATIONS))
        if (not isinstance(operations, list) or not operations or len(operations) > len(OPERATIONS)
                or any(not isinstance(operation, str) or operation not in OPERATIONS for operation in operations)
                or len(set(operations)) != len(operations)):
            raise AssistantError("invalid_operation", "此测量操作不受支持。")
        try:
            owner = require_access(actor_provider())
            with current_app.extensions["session_factory"]() as session:
                limit_wait(session, monotonic() + 8)
                actor = load_current_actor(session, owner)
                secret, conversation = current_app.config["JWT_SECRET"], body["conversation_id"]
                if len(targets) == 2:
                    result = compare_runs(session, actor, secret, conversation, targets, region, set(operations))
                else:
                    run, selection = resolve_run(session, actor, secret, conversation, targets[0])
                    result = {"items": [measure_run(session, actor, run, selection, region, set(operations))]}
        except (CatalogError, RunError) as error:
            raise AssistantError(error.code, str(error), error.status) from error
        except (DBAPIError, OSError):
            raise unavailable() from None
        return jsonify(result)
