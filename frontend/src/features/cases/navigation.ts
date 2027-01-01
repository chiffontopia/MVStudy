import type { LocationQuery } from "vue-router";
import type { CaseQuery } from "./api";

export function caseSourceAnchor(materialId: string, section: number): string {
  return section === 0 ? "material-" + materialId : "sec-" + materialId + "-" + section;
}

export function caseFilters(query: LocationQuery): CaseQuery {
  const filters: CaseQuery = {};
  for (const name of ["q", "category", "level"] as const) {
    const value = query[name];
    if (typeof value === "string" && value) filters[name] = value;
  }
  return filters;
}
