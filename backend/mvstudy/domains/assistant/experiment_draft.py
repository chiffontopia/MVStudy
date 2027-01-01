"""Validate bounded G3 draft proposals; never submit an experiment."""

import math
import re
import unicodedata
from base64 import b64decode

from flask import current_app, jsonify, request

from mvstudy.domains.cases import CatalogError, read_case, read_material
from mvstudy.domains.experiments import RunError, catalog, validate_input_image
from mvstudy.domains.platform import FileTooLarge, InvalidFile, create_file, file_upload_limit, load_current_actor, read_file, safe_name

from .events import limit_wait
from .turns import AssistantError


ALGO_KEYS = {"algorithm_id", "algorithm_version"}
CASE_KEYS = {"case_id", "version"}
MAX_NUMBER = 2**53 - 1
TOKEN = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _number(value):
    return type(value) in (int, float) and abs(value) <= MAX_NUMBER and math.isfinite(value)


def _params(value):
    return (isinstance(value, dict) and len(value) <= 20 and all(
        TOKEN.fullmatch(name) and (type(item) is bool or _number(item)
                                  or isinstance(item, str) and len(item) <= 128 and "\0" not in item)
        for name, item in value.items()
    ))


def draft_input(value):
    if value is None:
        return None
    if (isinstance(value, dict) and isinstance(value.get("case_id"), str) and TOKEN.fullmatch(value["case_id"])
            and type(value.get("version")) is int and 1 <= value["version"] < 2**31):
        if value.keys() == CASE_KEYS:
            return value
        if (value.keys() - {"focus"} == CASE_KEYS | ALGO_KEYS | {"revision", "params"}
                and type(value["revision"]) is int and 1 <= value["revision"] <= MAX_NUMBER
                and _params(value["params"])
                and ("focus" not in value or isinstance(value["focus"], str) and TOKEN.fullmatch(value["focus"]))
                and all(value[key] is None or isinstance(value[key], str) and TOKEN.fullmatch(value[key]) for key in ALGO_KEYS)
                and (value["algorithm_id"] is None) == (value["algorithm_version"] is None)):
            return value
    raise AssistantError("invalid_params", "实验方案格式无效。")


def case_of(value):
    return {key: value[key] for key in CASE_KEYS}


def _permitted_param(value, rule):
    kind = rule["type"]
    if kind == "boolean":
        return type(value) is bool
    if kind == "string":
        # Free-form labels are editable locally, but are not model context or proposals.
        return isinstance(value, str) and value in rule.get("enum", ())
    return (_number(value) and (kind != "integer" or type(value) is int)
            and rule.get("minimum", -MAX_NUMBER) <= value <= rule.get("maximum", MAX_NUMBER))


def draft_scope(factory, owner_id, draft, deadline):
    with factory() as session:
        limit_wait(session, deadline)
        actor = load_current_actor(session, owner_id)
        case = case_of(draft)
        read_case(session, actor, **case)
        if "revision" not in draft:
            return {"case": case, "base_revision": None}
        items = catalog(session, actor, **case)["items"]
        algorithm = next((item for item in items if all(item[key] == draft[key] for key in ALGO_KEYS)), None)
        rules = algorithm["input_schema"]["properties"]["params"]["properties"] if algorithm else {}
        rules = {name: rule for name, rule in rules.items() if rule["type"] != "string" or "enum" in rule}
        params = {name: value for name, value in draft["params"].items()
                  if name in rules and _permitted_param(value, rules[name])}
        return {"revision": draft["revision"], "rules": rules, "params": params,
                **({"focus": draft["focus"]} if draft.get("focus") in rules else {})}


def _explicit_change(question, patch, rules, focus):
    text = unicodedata.normalize("NFKC", question).strip().lower()
    command = re.search(r"(?:改|调|设(?:置)?)(?:成|为|到)\s*(.+)|\b(?:set|change)\b.+?\bto\s+(.+)", text)
    if (len(patch) != 1 or not command
            or re.search(r"[?？]|如果|假如|会怎样|会不会|是否|能否|怎么样|不要|别|不用|不能|无需|禁止|拒绝|先不|what if|would|don't|\bnot\b", text)):
        return False
    (name, value), = patch.items()
    mentioned = {key for key, rule in rules.items() if re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", text)
                 or rule.get("description") and rule["description"] in text}
    if mentioned and mentioned != {name} or not mentioned and len(rules) > 1 and name != focus:
        return False
    operand = (command.group(1) or command.group(2)).rstrip("。！! ")
    if type(value) is str:
        return operand == value.lower()
    if type(value) is bool:
        return operand in ({"true", "开启", "勾选"} if value else {"false", "关闭", "取消"})
    number = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)(?:\s*(?:像素|px))?\.?", operand)
    return bool(number and float(number[1]) == value)


def draft_decision(proposal, aliases, mapped, draft, question):
    if not isinstance(proposal, dict):
        raise ValueError("Invalid experiment proposal")
    mode = proposal.get("mode")
    if mode == "prepare" and proposal.keys() == {"mode", "target"}:
        target = proposal["target"]
        if isinstance(target, str) and ((mapped and target == "recommended" and aliases) or (not mapped and target in aliases)):
            case = next(iter(aliases.values())) if target == "recommended" else aliases[target]
            return {"case": case_of(case), "base_revision": None}
    if mode in ("apply", "suggest") and proposal.keys() == {"mode", "params"} and draft:
        patch = proposal["params"]
        rules = draft["rules"]
        if patch and _params(patch) and all(name in rules and _permitted_param(value, rules[name]) for name, value in patch.items()):
            apply = mode == "apply" and _explicit_change(question, patch, rules, draft.get("focus"))
            return {"base_revision": draft["revision"], "params": patch, "apply": apply}
    raise ValueError("Invalid experiment proposal")


def register_experiment_inputs(api, actor_provider):
    @api.post("/assistant/experiment-inputs")
    def experiment_input():
        actor = actor_provider()
        if not actor:
            raise AssistantError("unauthenticated", "请登录。", 401)
        if not {"case.read", "run.create"} <= set(actor["permissions"]):
            raise AssistantError("forbidden", "当前账号不能为实验准备图片。", 403)
        limit = file_upload_limit()
        factory = current_app.extensions["session_factory"]
        try:
            with factory() as session:
                body = request.get_json(silent=True) if request.is_json else None
                if isinstance(body, dict) and body.keys() == {"input_file_id"} and isinstance(body["input_file_id"], str) and TOKEN.fullmatch(body["input_file_id"]):
                    source = read_file(session, actor, body["input_file_id"])
                    if source is None:
                        raise AssistantError("not_found", "输入图片不可读取。", 404)
                    row, data = source
                    if len(data) > limit:
                        raise FileTooLarge()
                    media_type = validate_input_image(data)
                    return jsonify(file_id=row.file_id, name=row.name, media_type=media_type)
                if (isinstance(body, dict) and body.keys() == CASE_KEYS | {"material_id"}
                        and isinstance(body["material_id"], str) and TOKEN.fullmatch(body["material_id"])):
                    case = draft_input(case_of(body))
                    sample = read_material(session, actor, **case, material_id=body["material_id"])
                    if not sample.get("png_base64"):
                        raise AssistantError("sample_unavailable", "该版本的样图无法读取，请选择其他图片。", 400)
                    data = b64decode(sample["png_base64"])
                    name = "课程样图.png"
                elif not request.is_json and not request.form and set(request.files) == {"file"} and len(request.files.getlist("file")) == 1:
                    upload = request.files["file"]
                    name = safe_name(upload.filename, "实验图片")
                    data = upload.read(limit + 1)
                else:
                    raise AssistantError("invalid_files", "请选择一张实验图片。")
                if len(data) > limit:
                    raise FileTooLarge()
                media_type = validate_input_image(data)
                row = create_file(session, actor, name=name, media_type=media_type, data=data, max_bytes=limit)
                return jsonify(file_id=row.file_id, name=row.name, media_type=media_type), 201
        except (CatalogError, RunError, FileTooLarge, InvalidFile) as error:
            raise AssistantError(error.code, str(error), error.status) from error
