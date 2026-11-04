import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useCallBlock } from "./useCallBlock";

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
});
