import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Handler = (data?: unknown) => void;
const sdk = vi.hoisted(() => ({
  handlers: {} as Record<string, Handler>,
  options: {} as { onLogin?: () => void },
  send: vi.fn(),
}));

vi.mock("aircall-everywhere", () => ({
  default: class {
    constructor(options: { onLogin?: () => void }) {
      sdk.options = options;
    }
    on(event: string, handler: Handler) {
      sdk.handlers[event] = handler;
    }
    send(...args: unknown[]) {
      sdk.send(...args);
    }
  },
}));

import AircallPhonePanel from "./AircallPhone";

const emit = (event: string, data?: unknown) => act(() => sdk.handlers[event]?.(data));

describe("AircallPhonePanel", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    sdk.handlers = {};
    sdk.send.mockReset();
    window.localStorage.clear();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("never dials the previous number when a second dial overlaps its retries", () => {
    render(<AircallPhonePanel />);
    // Agent not logged in yet: the first dial keeps retrying.
    act(() => window.__aircallDial?.("+15550000001", "Old prospect"));
    act(() => { vi.advanceTimersByTime(1200); });
    act(() => window.__aircallDial?.("+15550000002", "New prospect"));
    act(() => sdk.options.onLogin?.());
    act(() => { vi.advanceTimersByTime(5000); });

    const dialed = sdk.send.mock.calls.filter(([event]) => event === "dial_number").map(([, data]) => (data as { phone_number: string }).phone_number);
    expect(dialed.length).toBeGreaterThan(0);
    expect(new Set(dialed)).toEqual(new Set(["+15550000002"]));
  });

  it("treats an answered incoming call as answered and ends on disconnected", () => {
    render(<AircallPhonePanel />);
    emit("incoming_call", { from: "+15550000003" });
    expect(screen.getAllByText("Ringing...").length).toBeGreaterThan(0);

    emit("call_end_ringtone", { answer_status: "answered" });
    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.getAllByText("00:02").length).toBeGreaterThan(0);

    emit("call_end_ringtone", { answer_status: "disconnected" });
    expect(screen.getByText(/Call ended · 00:02/)).toBeInTheDocument();
  });

  it("does not let the last call's auto-reset wipe a new call", () => {
    render(<AircallPhonePanel />);
    emit("outgoing_call", { to: "+15550000004" });
    emit("call_ended", { duration: 12 });
    act(() => { vi.advanceTimersByTime(1000); });
    emit("incoming_call", { from: "+15550000005" });
    act(() => { vi.advanceTimersByTime(2500); });
    // The first call's 3 s timeout would have reset this call to idle.
    expect(screen.getAllByText("Ringing...").length).toBeGreaterThan(0);
  });
});
