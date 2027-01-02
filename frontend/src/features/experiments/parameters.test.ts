import { expect, test } from "vitest";
import type { Algorithm } from "./api";
import { firstParamConstraint } from "./parameters";

test("only the A1-registered edge algorithms use the dual-threshold hint", () => {
  const algorithm: Algorithm = {
    algorithm_id: "canny", algorithm_version: "1", name: "Canny", timeout_s: 5,
    input_schema: { properties: { params: { properties: {
      low: { type: "integer" }, high: { type: "integer" },
    } } } },
  };
  const equal = { low: 50, high: 50 };
  expect(firstParamConstraint(algorithm, equal)?.field).toBe("high");
  expect(firstParamConstraint({ ...algorithm, algorithm_id: "another-algorithm" }, equal)).toBeUndefined();
});
