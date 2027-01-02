import type { Algorithm, ParamValue } from "./api";

export function firstParamConstraint(algorithm: Algorithm | undefined, params: Record<string, ParamValue>) {
  for (const rule of algorithm?.param_constraints ?? []) {
    const value = Number(params[rule.field]);
    const invalid = rule.kind === "odd" ? value % 2 !== 1
      : rule.kind === "gt" ? value <= Number(params[rule.other])
      : value > Number(params[rule.other]);
    if (invalid) return { field: rule.field, text: rule.message };
  }
}
