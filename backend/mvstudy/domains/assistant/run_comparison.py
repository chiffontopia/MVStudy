"""Compare two authorized native PNGs without running either experiment again."""

from time import monotonic

from PIL import ImageChops
from sqlalchemy.exc import DBAPIError

from mvstudy.domains.cases import CatalogError
from mvstudy.domains.experiments import RunError, require_access
from mvstudy.domains.platform import load_current_actor

from .events import limit_wait
from .measurements import (
    OPERATIONS, _box, _pixels, input_image, measure_pixels, measure_run, outbound_measurement, read_run_output,
    resolve_run, supported_algorithm, unavailable,
)
from .turns import AssistantError


def measure_targets(factory, actor, secret, conversation_id, targets, region, operations):
    try:
        owner_id = require_access(actor)
        with factory() as session:
            limit_wait(session, monotonic() + 8)
            actor = load_current_actor(session, owner_id)
            if len(targets) == 2:
                return compare_runs(session, actor, secret, conversation_id, targets, region, operations)
            run, selection = resolve_run(session, actor, secret, conversation_id, targets[0])
            return {"items": [measure_run(session, actor, run, selection, region, operations)]}
    except (CatalogError, RunError) as error:
        raise AssistantError(error.code, str(error), error.status) from error
    except (DBAPIError, OSError):
        raise unavailable() from None


def compare_runs(session, actor, secret, conversation, targets, region=None, operations=OPERATIONS):
    runs = [resolve_run(session, actor, secret, conversation, target) for target in targets]
    images = [read_run_output(session, actor, run) for run, _ in runs]
    inputs = [
        input_image(session, actor, selection, output.size) if supported_algorithm(run) else (None, None, None)
        for (run, selection), output in zip(runs, images)
    ]
    items = [
        measure_pixels(run, output, original, basis, region, operations)
        for (run, _), output, (original, basis, _) in zip(runs, images, inputs)
    ]
    a, b = (run for run, _ in runs)
    (_, selection_a), (_, selection_b) = runs
    algorithm = supported_algorithm(a)
    data_a, data_b = (data for _, _, data in inputs)
    comparison = {"scope": "output_only", "metrics": {}, "attribution": {"kind": "unverified"}}
    result = {"items": items, "comparison": comparison}
    if images[0].size != images[1].size:
        reason = "size_mismatch"
    elif a["source"] != b["source"] or algorithm is None:
        reason = "output_semantics"
    elif data_a is None or data_b is None:
        reason = "input_unverified"
    elif data_a != data_b:
        # shortcut: compare exact authorized bytes, recognize re-encoded equivalents only with a defined equivalence rule.
        reason = "input_mismatch"
    elif algorithm == "binary-segment" and selection_a["params"]["invert"] != selection_b["params"]["invert"]:
        reason = "polarity_mismatch"
    else:
        reason = None
    if reason:
        comparison["reason"] = reason
        return result

    before, after = (image.crop(_box(image.size, region)) if region else image for image in images)
    comparison["scope"] = "aligned_gray" if algorithm == "equalize" else "binary_mask"
    if "difference" in operations:
        if algorithm == "equalize":
            counts = ImageChops.difference(before, after).histogram()
            comparison["metrics"] = {"changed_pixels": _pixels(sum(counts[1:]))}
        else:
            added = ImageChops.subtract(after, before).histogram()[255]
            removed = ImageChops.subtract(before, after).histogram()[255]
            comparison["metrics"] = {"added_pixels": _pixels(added), "removed_pixels": _pixels(removed),
                                     "net_pixels": _pixels(added - removed)}
    params_a, params_b = (selection["params"] for _, selection in runs)
    if params_a.keys() == params_b.keys():
        changes = [name for name in params_a if params_a[name] != params_b[name]]
        if len(changes) == 1:
            name, = changes
            comparison["attribution"] = {
                "kind": "single_parameter", "parameter": name, "from": params_a[name], "to": params_b[name],
            }
        else:
            comparison["attribution"] = {"kind": "multiple_parameters" if changes else "same_parameters"}
    return result


def outbound_comparison(result):
    comparison = result["comparison"]
    attribution = comparison["attribution"]
    kind = attribution["kind"]
    summary = {"kind": kind}
    if kind == "single_parameter":
        before, after = attribution["from"], attribution["to"]
        summary["parameter"] = attribution["parameter"]
        if type(before) is type(after) and type(before) in {int, float}:
            summary["direction"] = "decreased" if after < before else "increased"
    return {"items": [outbound_measurement(item) for item in result["items"]],
            "comparison": comparison | {"attribution": summary}}
