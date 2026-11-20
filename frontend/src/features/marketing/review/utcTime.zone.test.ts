import { afterEach, describe, expect, it } from "vitest";

import { setViewerZone, stamp, TEAM_ZONE, viewerZone, zoneLabel } from "./utcTime";

const stored = "2026-11-18T05:00:00"; // 05:00 UTC = 10:30 IST
const original = process.env.TZ;
const inBrowserZone = (zone: string) => {
  process.env.TZ = zone;
};

afterEach(() => {
  setViewerZone(null);
  if (original === undefined) delete process.env.TZ;
  else process.env.TZ = original;
});

describe("the zone a time is shown in", () => {
  it("is IST, named, for a viewer with no work zone whose browser says UTC (never a bare UTC)", () => {
    for (const zone of ["UTC", "Etc/UTC"]) {
      inBrowserZone(zone);
      expect(viewerZone()).toBe(TEAM_ZONE);
      expect(stamp(stored)).toMatch(/10:30\s?am IST$/i);
      expect(stamp(stored)).not.toContain("UTC");
    }
  });

  it("is the viewer's own work zone, named, when one is set", () => {
    inBrowserZone("UTC");
    setViewerZone("America/Los_Angeles");
    expect(stamp(stored)).toMatch(/9:00\s?pm PST$/i);
    expect(stamp(stored)).not.toContain("IST");
    expect(zoneLabel(new Date(`${stored}Z`))).toBe("PST");
  });

  it("falls back to the browser's zone, named, when it is a real one and no work zone is set", () => {
    inBrowserZone("Asia/Tokyo");
    expect(viewerZone()).toBe("Asia/Tokyo");
    expect(stamp(stored).endsWith(" GMT+9")).toBe(true);
  });

  it("ignores a work zone that is not a zone", () => {
    inBrowserZone("UTC");
    setViewerZone("Not/AZone");
    expect(viewerZone()).toBe(TEAM_ZONE);
  });
});
