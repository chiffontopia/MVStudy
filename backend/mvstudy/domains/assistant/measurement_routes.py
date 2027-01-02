"""The private local G5 API serves one measurement or an ordered A/B comparison."""

from flask import current_app, jsonify, request

from .experiment_draft import TOKEN
from .measurements import OPERATIONS, region_input, run_targets
from .run_comparison import measure_targets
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
        return jsonify(measure_targets(current_app.extensions["session_factory"], actor_provider(),
                                       current_app.config["JWT_SECRET"], body["conversation_id"],
                                       targets, region, set(operations)))
