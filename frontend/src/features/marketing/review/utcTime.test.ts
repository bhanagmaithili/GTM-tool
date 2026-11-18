import { afterEach, describe, expect, it, vi } from "vitest";

import { formatDateTime, formatRelative } from "@/shared/lib/format";

import { utc } from "./utcTime";

describe("utc", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("reads a time with no offset as UTC and leaves anything else alone", () => {
    expect(utc("2026-11-18T05:00:00")).toBe("2026-11-18T05:00:00Z");
    expect(utc("2026-11-18T05:00:00.123456")).toBe("2026-11-18T05:00:00.123456Z");
    expect(utc("2026-11-18T05:00:00Z")).toBe("2026-11-18T05:00:00Z");
    expect(utc("2026-11-18T10:30:00+05:30")).toBe("2026-11-18T10:30:00+05:30");
    expect(utc("2026-11-18")).toBe("2026-11-18");
    expect(utc(null)).toBeNull();
    expect(utc(undefined)).toBeUndefined();
  });

  it("makes a stored 05:00 UTC time the same instant for every reader, and 'N hours ago' right", () => {
    const stored = "2026-11-18T05:00:00";
    expect(new Date(utc(stored) as string).getTime()).toBe(Date.UTC(2026, 10, 18, 5, 0, 0));
    expect(formatDateTime(utc(stored))).toBe(formatDateTime(new Date(Date.UTC(2026, 10, 18, 5, 0, 0))));
    const now = new Date(Date.UTC(2026, 10, 18, 11, 0, 0));
    expect(formatRelative(utc(stored), now)).toBe(new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(-6, "hour"));
  });
});
