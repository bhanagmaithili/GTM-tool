import { describe, expect, it } from "vitest";

import { rowsBelowGate } from "./gateRows";

const m = (label: string, value: number, target: number | null, tracked = true) => ({ key: label, label, value, target, percent: target ? (100 * value) / target : null, unit: "count" as const, tracked, help: "" });

describe("rowsBelowGate", () => {
  it("names the tracked rows with a target that are under the line, and nothing else", () => {
    expect(rowsBelowGate([m("Touches (email, calls, LinkedIn)", 900, 1000), m("Call dials", 590, 800), m("Emails", 5, null), m("ROI reviews", 0, 9, false)], 80)).toBe("Call dials 74%");
    expect(rowsBelowGate([m("Call dials", 700, 800)], 80)).toBe("");
  });
});
