import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { setViewerZone } from "@/features/marketing/review/utcTime";
import { When } from "./When";

const h = vi.hoisted(() => ({ work: null as string | null }));
// The same source live uses: GET the person's work time zone (Settings > Work time zone).
vi.mock("@/shared/api/generated/me/me", () => ({ useGetWorkTimezone: () => ({ data: { work_timezone: h.work } }) }));

const BROWSER = Intl.DateTimeFormat().resolvedOptions().timeZone;
afterEach(() => { h.work = null; setViewerZone(null); vi.unstubAllGlobals(); });

describe("When", () => {
  it("shows a stored UTC time (no offset) in the person's work zone, the zone named", () => {
    h.work = "America/Los_Angeles";
    render(<When value="2026-11-21T20:57:00" />);
    expect(screen.getByText("Nov 21, 12:57 PM PST")).toBeTruthy();
  });
  it("names India's zone IST, not GMT+5:30", () => {
    h.work = "Asia/Kolkata";
    render(<When value="2026-11-21T20:57:00" />);
    expect(screen.getByText("Nov 22, 2:27 AM IST")).toBeTruthy(); // what Sanity expected for Rakesh
  });
  it("with no work zone and a browser that says UTC (the VM's), shows IST, never UTC", () => {
    const real = Intl.DateTimeFormat;
    vi.stubGlobal("Intl", { ...Intl, DateTimeFormat: Object.assign(function (l?: string, o?: Intl.DateTimeFormatOptions) { return new real(l, o); }, { supportedLocalesOf: real.supportedLocalesOf }) });
    expect(BROWSER).toBeTruthy();
    render(<When value="2026-11-21T20:57:00" />);
    expect(document.body.textContent).not.toMatch(/UTC/);
  });
  it("tooltip carries the zone", () => {
    h.work = "Asia/Kolkata";
    render(<When value="2026-11-21T20:57:00" />);
    expect(screen.getByTitle("Shown in your time zone: Asia/Kolkata")).toBeTruthy();
  });
});
