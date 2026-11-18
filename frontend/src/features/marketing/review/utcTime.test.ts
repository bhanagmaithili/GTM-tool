import { afterEach, describe, expect, it, vi } from "vitest";

import { formatDateTime, formatRelative } from "@/shared/lib/format";

import { stamp, utc, zoneLabel } from "./utcTime";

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

describe("zone label", () => {
  const stored = "2026-11-18T05:00:00";
  const original = process.env.TZ;
  const inZone = (zone: string) => {
    process.env.TZ = zone;
  };
  afterEach(() => {
    if (original === undefined) delete process.env.TZ;
    else process.env.TZ = original;
  });

  it("says IST for a reader in India, for either spelling of the zone", () => {
    for (const zone of ["Asia/Kolkata", "Asia/Calcutta"]) {
      inZone(zone);
      expect(zoneLabel(new Date(`${stored}Z`))).toBe("IST");
      expect(stamp(stored).endsWith(" IST")).toBe(true);
    }
  });

  it("says the reader's own short zone name elsewhere, never IST", () => {
    inZone("America/Los_Angeles");
    expect(zoneLabel(new Date(`${stored}Z`))).toBe("PST");
    expect(stamp(stored).endsWith(" PST")).toBe(true);
    expect(stamp(stored)).not.toContain("IST");
    inZone("Asia/Tokyo");
    expect(stamp(stored)).not.toContain("IST");
    expect(stamp(stored).endsWith(" GMT+9")).toBe(true);
  });

  it("shows no time as a dash and adds no zone to it", () => {
    expect(stamp(null)).toBe("—");
    expect(stamp(undefined)).toBe("—");
    expect(stamp("not a time")).toBe("—");
  });
});
