import { describe, expect, it } from "vitest";

import { decisionLabel, needsReason } from "./labels";

describe("qualification answers", () => {
  it("read Go, Go small and Skip, and every other kind keeps its words", () => {
    expect(["go", "go_with_changes", "no_go"].map((d) => decisionLabel("qualification", d))).toEqual(["Go", "Go small", "Skip"]);
    expect(["go", "go_with_changes", "no_go"].map((d) => decisionLabel("finance", d))).toEqual(["Go", "Go with changes", "No go"]);
    expect(decisionLabel("qualification", "more_info")).toBe("Ask for more information");
  });

  it("need a reason on every qualification answer, and only some answers elsewhere", () => {
    expect(["go", "go_with_changes", "no_go"].every((d) => needsReason("qualification", d))).toBe(true);
    expect(needsReason("finance", "go")).toBe(false);
    expect(needsReason("finance", "no_go")).toBe(true);
  });
});
