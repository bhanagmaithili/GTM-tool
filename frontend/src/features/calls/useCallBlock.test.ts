import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CALL_CAP, planRun, useCallBlock } from "./useCallBlock";

// A Tuesday, 2:00 pm in New York and 7:00 pm in London.
const TUESDAY = new Date("2026-11-03T19:00:00Z");

afterEach(() => vi.useRealTimers());

describe("a calling run (spec 53.6: unknown never blocks a call)", () => {
  it("reaches someone whose time zone is unknown, and dials them, after the people known to be in their hours", () => {
    const rows = [
      { id: "unknown", name: "Una Known", phone: "+12005550147", status: null, timezone: "America/New_York", timezone_source: "fallback" },
      { id: "london", name: "Lon Don", phone: "+442071234567", status: null, timezone: "Europe/London", timezone_source: "inferred" },
      { id: "empty", name: "Em Pty", phone: "+15555550100", status: null, timezone: null, timezone_source: null },
      { id: "newyork", name: "New York", phone: "+12125550147", status: null, timezone: "America/New_York", timezone_source: "verified" },
    ];
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(TUESDAY);
    const { result } = renderHook(() => useCallBlock(rows, []));
    expect(result.current.first?.id).toBe("newyork");
    act(() => result.current.open("newyork", "+12125550147"));
    expect(result.current.next?.id).toBe("unknown");
    act(() => result.current.advance("unknown"));
    expect(result.current.target).toEqual({ prospectId: "unknown", phone: "+12005550147", dialOnOpen: true });
    expect(result.current.next?.id).toBe("london");
  });

  it("runs down rows the page doesn't hold, such as everyone a many-account search found", () => {
    const onPage = [{ id: "a", name: "On Page", phone: "+12125550147", status: null, timezone: "America/New_York", timezone_source: "verified" }];
    const everyone = [
      ...onPage,
      { id: "b", name: "Beyond One", phone: "+12125550148", status: null, timezone: "America/New_York", timezone_source: "verified" },
      { id: "c", name: "No Number", phone: null, status: null },
    ];
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(TUESDAY);
    const { result } = renderHook(() => useCallBlock(onPage, []));
    let count = 0;
    act(() => {
      count = result.current.startWith(everyone);
    });
    expect(count).toBe(2);
    expect(result.current.target?.prospectId).toBe("a");
    expect(result.current.next?.id).toBe("b");
    act(() => {
      count = result.current.startWith([everyone[2]]);
    });
    expect(count).toBe(0);
  });

  it("takes at most 300 people in a run, those in their calling hours first, and says how many could be called", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(TUESDAY);
    const rows = [
      { id: "late", name: "Out Of Hours", phone: "+442071234567", status: null, timezone: "Europe/London", timezone_source: "inferred" },
      ...Array.from({ length: 400 }, (_, index) => ({ id: `ny${index}`, name: `NY ${index}`, phone: "+12125550147", status: null, timezone: "America/New_York", timezone_source: "verified" })),
    ];
    const run = planRun(rows, []);
    expect(run.total).toBe(401);
    expect(run.rows).toHaveLength(CALL_CAP);
    expect(run.rows[0].id).toBe("ny0");
    expect(run.rows.some((row) => row.id === "late")).toBe(false);
    const { result } = renderHook(() => useCallBlock([], []));
    let count = 0;
    act(() => {
      count = result.current.startWith(rows);
    });
    expect(count).toBe(CALL_CAP);
  });
});
