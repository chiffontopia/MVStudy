import type { Algorithm, ParamValue } from "./api";

export function firstParamConstraint(algorithm: Algorithm | undefined, params: Record<string, ParamValue>) {
  if (!algorithm) return;
  // shortcut: local hints for the registered A1 fields, use server rule metadata if A1 later exposes it.
  const fields = algorithm.input_schema.properties.params.properties;
  if (["edge", "canny"].includes(algorithm.algorithm_id) && fields.low && fields.high
    && Number(params.low) >= Number(params.high)) {
    return { field: "high", text: "高阈值必须大于低阈值。" };
  }
  if (algorithm.algorithm_id === "hsv-segment" && fields.hue_min && fields.hue_max
    && Number(params.hue_min) > Number(params.hue_max)) {
    return { field: "hue_min", text: "色相下限不能大于上限。" };
  }
  for (const field of ["filter_size", "kernel_size"]) {
    if (fields[field] && Number(params[field]) % 2 === 0) {
      return { field, text: "核尺寸必须是奇数。" };
    }
  }
}
