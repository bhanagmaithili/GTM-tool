import { describe, expect, it } from "vitest";

import { formatDateTime, formatDay, formatMoney, formatNumber, formatRelative, formatStoredTime, humanize, initials } from "./format";

describe("format helpers", () => {
  it("reads a change log's stored times as UTC and its days as days", () => {
    expect(formatStoredTime("2026-10-29T17:00:00")).toBe(formatDateTime("2026-10-29T17:00:00Z"));
    expect(formatStoredTime("2026-10-29T17:00:00.123456+00:00")).toBe(formatDateTime("2026-10-29T17:00:00Z"));
    expect(formatStoredTime("2027-02-12")).toBe(formatDay("2027-02-12"));
    expect(formatStoredTime("Rae Rep")).toBeNull();
    expect(formatStoredTime("2026-10-29 was the day")).toBeNull();
  });

  it("shows a dash for missing values", () => {
    expect(formatNumber(null)).toBe("—");
    expect(formatMoney(undefined)).toBe("—");
    expect(formatRelative(null)).toBe("—");
    expect(humanize("")).toBe("—");
  });

  it("formats money in the given currency", () => {
    expect(formatMoney(1500, "EUR")).toContain("1,500");
    expect(formatMoney("2500.40", "USD")).toContain("2,500");
  });

  it("describes times relative to now", () => {
    const now = new Date("2026-10-27T12:00:00Z");
    expect(formatRelative("2026-10-27T10:00:00Z", now)).toBe("2 hours ago");
    expect(formatRelative("2026-10-27T11:59:50Z", now)).toBe("just now");
  });

  it("turns enum values into words", () => {
    expect(humanize("not_interested")).toBe("Not interested");
  });

  it("builds initials from first and last names", () => {
    expect(initials("Jordan Blake")).toBe("JB");
    expect(initials("Cher")).toBe("C");
    expect(initials(null)).toBe("?");
  });
});

describe("formatDay", () => {
  it("keeps a date-only value on its calendar day in any time zone", () => {
    expect(formatDay("2027-02-12")).toBe(new Date(2027, 1, 12).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }));
    expect(formatDay(null)).toBe("—");
  });
});
