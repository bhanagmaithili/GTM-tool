import { describe, expect, it } from "vitest";

import { etaText, fileSlug, importErrors, importPercent, importState } from "./importProgress";

describe("import progress", () => {
  it("names each import status", () => {
    expect(importState({ status: "awaiting_confirmation" })).toBe("review");
    expect(importState({ status: "processing" })).toBe("running");
    expect(importState({ status: "pending" })).toBe("running");
    expect(importState({ status: "cancelled" })).toBe("kept");
    expect(importState({ status: "completed" })).toBe("done");
  });

  it("works out progress and time left", () => {
    expect(importPercent({ processed_rows: 5, total_rows: 20 })).toBe(25);
    expect(importPercent({ processed_rows: 0, total_rows: 0 })).toBe(0);
    expect(etaText(40)).toBe("under a minute left");
    expect(etaText(600)).toBe("about 10 min left");
    expect(etaText(5400)).toBe("about 1 h 30 min left");
    expect(etaText(null)).toBeNull();
  });

  it("reads the error log in either shape and skips junk", () => {
    expect(importErrors([{ name: "Acme", error: "No domain" }, "Row 7 was empty", { error: "Timed out" }, 3, null])).toEqual([
      "Acme: No domain",
      "Row 7 was empty",
      "Timed out",
    ]);
    expect(importErrors(null)).toEqual([]);
  });

  it("turns a file name into a download name", () => {
    expect(fileSlug("Q4 TAL – EMEA.xlsx")).toBe("q4-tal-emea");
  });
});
