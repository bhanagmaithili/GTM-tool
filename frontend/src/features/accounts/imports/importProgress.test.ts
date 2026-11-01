import { describe, expect, it } from "vitest";

import { etaText, fileSlug, importErrors, importPercent, importState } from "./importProgress";

describe("import progress", () => {
  it("names each import status", () => {
    const updated_at = new Date().toISOString();
    expect(importState({ status: "awaiting_confirmation", updated_at })).toBe("kept");
    expect(importState({ status: "processing", updated_at })).toBe("running");
    expect(importState({ status: "pending", updated_at })).toBe("running");
    expect(importState({ status: "cancelled", updated_at })).toBe("kept");
    expect(importState({ status: "completed", updated_at })).toBe("done");
  });

  it("calls an import that stopped moving failed, rather than saving forever", () => {
    const now = Date.parse("2026-11-01T12:00:00Z");
    expect(importState({ status: "pending", updated_at: "2026-10-27T09:00:00Z" }, now)).toBe("failed");
    expect(importState({ status: "processing", updated_at: "2026-11-01T11:30:00Z" }, now)).toBe("running");
    // A finished one stays finished however old it is.
    expect(importState({ status: "completed", updated_at: "2026-01-01T09:00:00Z" }, now)).toBe("done");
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
