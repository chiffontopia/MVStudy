"""G5: use the real A3 result at native resolution and never infer run parameters."""

from dataclasses import dataclass
from io import BytesIO
from itertools import islice
import re
from time import monotonic

from PIL import Image, ImageChops
from sqlalchemy.exc import DBAPIError

from mvstudy.domains.cases import CatalogError, read_case
from mvstudy.domains.experiments import RunError, get_run, read_output, require_access
from mvstudy.domains.platform import load_current_actor, read_file

from .chat_store import linked_runs, owned_conversation
from .events import limit_wait
from .experiment_draft import TOKEN
from .run_actions import read_run_receipt
from .turns import AssistantError


OPERATIONS = {"pixels", "histogram", "region", "difference"}
FIELDS = ("x", "y", "width", "height")
MAX_SIDE = 4096  # Same original-resolution limit as A2.
SCOPE = {"cv-04-binary-segment": "binary-segment", "cv-08-morphology": "morphology",
         "cv-10-equalize": "equalize", "cv-11-canny": "canny"}
HALVES = ("left_half", "right_half", "top_half", "bottom_half")
COURSE_HINTS = {"cv-04-binary-segment": "阈值 反选",
                "cv-08-morphology": "开运算 前景 腐蚀 膨胀",
                "cv-10-equalize": "灰度 直方图 均衡化",
                "cv-11-canny": "强边 弱边 连通 追踪 双阈值"}


@dataclass(frozen=True)
class RunEvidenceScope:
    conversation_id: str
    secret: str
    targets: tuple
    cases: tuple = ()
    comparison: bool = False

    @property
    def tool(self):
        return "compare_runs" if self.comparison else "measure_run"

    @property
    def alias(self):
        return "pair_1" if self.comparison else "run_1"


def target_input(target):
    if (not isinstance(target, dict) or not {"run_id"} <= target.keys() <= {"run_id", "receipt"}
            or not isinstance(target["run_id"], str) or not TOKEN.fullmatch(target["run_id"])
            or ("receipt" in target and (not isinstance(target["receipt"], str) or len(target["receipt"]) > 8192))):
        raise AssistantError("invalid_target", "请指定同一会话中的运行。")
    return target


def run_targets(targets, *, minimum=0):
    if not isinstance(targets, list) or not minimum <= len(targets) <= 2:
        raise AssistantError("invalid_target", "请选择同一会话中的一项或两项运行。")
    targets = tuple(map(target_input, targets))
    if len(targets) == 2 and targets[0]["run_id"] == targets[1]["run_id"]:
        raise AssistantError("invalid_target", "对比需要两项不同的运行。")
    return targets


def region_input(region):
    if (not isinstance(region, dict) or set(region) != set(FIELDS)
            or any(type(region[key]) is not int for key in FIELDS)
            or not (0 <= region["x"] < MAX_SIDE and 0 <= region["y"] < MAX_SIDE
                    and 0 < region["width"] <= MAX_SIDE and 0 < region["height"] <= MAX_SIDE)):
        raise AssistantError("invalid_region", "区域须使用左上原点的整数坐标和正宽高。")
    return region


def named_halves(question):
    # shortcut: resolve explicitly named halves; use a region selector for compound or exclusion requests.
    directions = set(re.findall(r"([左右上下])半(?:区|边|部|幅)", question))
    if re.search(r"除了|除去|排除|以外|之外|不要|不看|不算|而不是|全图|整图", question):
        return ()
    return tuple(half for direction, half in zip("左右上下", HALVES) if direction in directions)


def _box(size, region):
    width, height = size
    if isinstance(region, str):
        region = {
            "left_half": {"x": 0, "y": 0, "width": width // 2, "height": height},
            "right_half": {"x": width // 2, "y": 0, "width": width - width // 2, "height": height},
            "top_half": {"x": 0, "y": 0, "width": width, "height": height // 2},
            "bottom_half": {"x": 0, "y": height // 2, "width": width, "height": height - height // 2},
        }[region]
        region_input(region)
    if region is None:
        return (0, 0, width, height)
    x, y, w, h = (region[key] for key in FIELDS)
    if x + w > width or y + h > height:
        raise AssistantError("invalid_region", "区域超出原图范围。")
    return (x, y, x + w, y + h)


def unavailable():
    return AssistantError("measurement_unavailable", "无法读取可测量的实验产物。", 503)


def _decode(data, *, input_image=False):
    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG") if input_image else ("PNG",)) as image:
            if max(image.size) > MAX_SIDE or getattr(image, "n_frames", 1) != 1:
                raise unavailable()
            return image.convert("L") if input_image else image.copy()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise unavailable() from None


def _pixels(value):
    return {"value": value, "unit": "px"}


def _ratio(value, denominator):
    return {"value": value / denominator if denominator else None, "unit": "ratio", "denominator": denominator}


def input_image(session, actor, selection, size):
    if selection is None:
        return None, "receipt_missing", None
    original = read_file(session, actor, selection["input_file_id"])
    if original is None:
        return None, "input_unavailable", None
    image = _decode(original[1], input_image=True)
    if image.size != size:
        raise unavailable()
    return image, "verified", original[1]


def resolve_run(session, actor, secret, conversation_id, target):
    """Authorize current account, G4 association, A3 selection and (if present) G4 receipt."""
    owner = require_access(actor)
    owned_conversation(session, owner, conversation_id)
    run_id = target["run_id"]
    if not any(link.run_id == run_id for link in linked_runs(session, conversation_id)):
        raise AssistantError("not_found", "该会话没有此运行。", 404)
    run = get_run(session, actor, run_id, include_source=True)
    case = run["source"]
    read_case(session, actor, case["case_id"], case["version"])
    selection = read_run_receipt(secret, actor, conversation_id, run_id, target["receipt"]) if "receipt" in target else None
    if selection and any(selection[key] != value for key, value in case.items()):
        raise AssistantError("invalid_receipt", "实验回执与运行版本不匹配。")
    return run, selection


def run_evidence_scope(factory, owner, secret, conversation_id, targets, enabled, deadline, question):
    comparison = len(targets) == 2 or bool(re.search(
        r"(?:对比|比较|差别|差异|区别).{0,12}(?:实验|运行|这两次|前后两次|第[一二12]次)|"
        r"(?:实验|运行|这两次|前后两次|第[一二12]次).{0,12}(?:对比|比较|差别|差异|区别)|"
        r"(?:第一次|第1次).{0,12}(?:第二次|第2次)|(?:第二次|第2次).{0,12}(?:第一次|第1次)",
        question,
    ))
    if not (conversation_id and (targets or enabled)):
        return None
    try:
        with factory() as session:
            limit_wait(session, deadline)
            owned_conversation(session, owner, conversation_id)
            actor = load_current_actor(session, owner)
            implicit = not targets
            if implicit:
                if not actor or "case.read" not in actor["permissions"]:
                    return None
                links = list(islice(linked_runs(session, conversation_id), 3 if comparison else 2))
                if not links:
                    return RunEvidenceScope(conversation_id, secret, (), comparison=True) if comparison else None
                if comparison:
                    ordinals = re.search(r"(?:第([一二12])次).{0,12}(?:第([一二12])次)", question)
                    if ordinals and len(links) >= 2 and ordinals[1] != ordinals[2]:
                        indexes = {"一": 0, "1": 0, "二": 1, "2": 1}
                        links = [links[indexes[ordinals[1]]], links[indexes[ordinals[2]]]]
                    elif len(links) != 2 or not re.search(r"这两次|(?:前后|这)两(?:个|项|次)(?:实验|运行)", question):
                        return RunEvidenceScope(conversation_id, secret, (), comparison=True)
                elif len(links) != 1:
                    return RunEvidenceScope(conversation_id, secret, ())
                targets = tuple({"run_id": link.run_id} for link in links)
            try:
                runs = [resolve_run(session, actor, secret, conversation_id, target)[0] for target in targets]
            except (CatalogError, RunError) as error:
                if implicit and error.status in {401, 403, 404}:
                    return None
                raise
    except (CatalogError, RunError) as error:
        raise AssistantError(error.code, str(error), error.status) from error
    except DBAPIError:
        raise unavailable() from None
    if not enabled:
        return None
    sources = tuple(dict.fromkeys((run["source"]["case_id"], run["source"]["version"]) for run in runs))
    cases = tuple({"case_id": case_id, "version": version} for case_id, version in sources
                  if sum(source[0] == case_id for source in sources) == 1)
    return RunEvidenceScope(conversation_id, secret, targets, cases, comparison)


def outbound_measurement(item):
    # Source IDs, receipts, image bytes, and parameters never go to the model.
    return {key: item[key] for key in ("size", "region", "metrics", "input_basis") if key in item} | {
        "histograms": {key: _brief_histogram(bins) for key, bins in item["histograms"].items()},
    }


def _brief_histogram(bins):
    nonzero = [[gray, count] for gray, count in enumerate(bins) if count]
    if len(nonzero) <= 16:
        return {"bin_width": 1, "nonzero_bins": nonzero}
    return {"bin_width": 16, "counts": [sum(bins[start:start + 16]) for start in range(0, 256, 16)]}


def read_run_output(session, actor, run):
    if run["status"] != "succeeded":
        raise AssistantError("run_not_succeeded", "仅可测量已成功的运行。", 409)
    if len(run["outputs"]) != 1:
        raise unavailable()
    run_id, file_id = run["run_id"], run["outputs"][0]["file_id"]
    try:
        return _decode(read_output(session, actor, run_id, file_id))
    except RunError as error:
        if error.status == 404:
            raise unavailable() from None
        raise


def supported_algorithm(run):
    source = run["source"]
    algorithm = source["algorithm_id"]
    if (source["version"], source["algorithm_version"]) == (1, "1") and SCOPE.get(source["case_id"]) == algorithm:
        return algorithm
    return None


def measure_run(session, actor, run, selection, region=None, operations=OPERATIONS):
    """Single-run G5 calculation shared with the comparison."""
    image = read_run_output(session, actor, run)
    original, basis, _ = input_image(session, actor, selection, image.size) if supported_algorithm(run) else (None, None, None)
    return measure_pixels(run, image, original, basis, region, operations)


def measure_pixels(run, image, original, basis, region, operations):
    x, y, right, bottom = box = _box(image.size, region)
    width, height = image.size
    result = {
        "run_id": run["run_id"], "source": run["source"] | {"file_id": run["outputs"][0]["file_id"]},
        "size": {"width": width, "height": height},
        "region": {"x": x, "y": y, "width": right - x, "height": bottom - y},
        "metrics": {}, "histograms": {},
    }
    algorithm = supported_algorithm(run)
    if algorithm is None:
        return result
    if image.mode != "L":
        raise unavailable()
    full = image.histogram()
    if algorithm != "equalize" and sum(full[1:255]):
        raise unavailable()
    crop = image if box == (0, 0, width, height) else image.crop(box)
    bins = full if crop is image else crop.histogram()
    result["input_basis"] = basis
    if algorithm == "equalize":
        if operations & {"pixels", "region"}:
            levels = [i for i, count in enumerate(bins) if count]
            result["metrics"] = {"gray_min": {"value": levels[0], "unit": "gray"},
                                 "gray_max": {"value": levels[-1], "unit": "gray"},
                                 "gray_levels": {"value": len(levels), "unit": "levels"}}
        if "histogram" in operations:
            result["histograms"]["output"] = bins
            if original is not None:
                result["histograms"]["input"] = original.crop(box).histogram()
        if original is not None and "difference" in operations:
            difference = ImageChops.difference(crop, original.crop(box))
            result["metrics"]["changed_pixels"] = _pixels(sum(bins) - difference.histogram()[0])
        return result
    if algorithm in {"binary-segment", "morphology"}:
        if operations & {"pixels", "region"}:
            result["metrics"] = {"foreground_pixels": _pixels(bins[255]), "foreground_ratio": _ratio(bins[255], sum(bins))}
        if original is not None:
            source_crop = original.crop(box)
            if algorithm == "binary-segment" and "histogram" in operations:
                result["histograms"]["input"] = source_crop.histogram()
            if algorithm == "morphology" and "difference" in operations:
                mask = source_crop.point([0] + [255] * 255)
                result["metrics"].update(
                    input_foreground_pixels=_pixels(mask.histogram()[255]),
                    added_pixels=_pixels(ImageChops.subtract(crop, mask).histogram()[255]),
                    removed_pixels=_pixels(ImageChops.subtract(mask, crop).histogram()[255]),
                )
        return result
    if operations & {"pixels", "region"}:
        result["metrics"] = {"edge_pixels": _pixels(bins[255]), "edge_density": _ratio(bins[255], sum(bins)),
                             "edge_share": _ratio(bins[255], full[255])}
    return result
