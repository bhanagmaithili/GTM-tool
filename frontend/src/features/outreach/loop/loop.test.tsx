import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Expectation } from "@/shared/api/generated/model";
import { ACK_WAIT_MS, compareVersions, loopAvailable, onExpectClosed, postExpectation } from "./bridge";
import { expectInWatchtower } from "./expectInWatchtower";
import { LoopLine } from "./LoopLine";
import { hopsOf } from "./loopHops";

const api = vi.hoisted(() => ({ make: vi.fn(), sent: vi.fn(), acked: vi.fn(), unreachable: vi.fn(), success: vi.fn(), message: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ makeLinkedinExpectation: api.make, linkedinExpectationSent: api.sent, linkedinExpectationAcked: api.acked, linkedinExpectationUnreachable: api.unreachable }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: Object.assign(vi.fn(), { success: api.success, message: api.message, error: vi.fn() }) }));

const EXPECTATION: Expectation = { id: "x1", draft_id: "d1", kind: "connect", address: "/in/dana", created_at: "2026-11-12T10:00:00Z", expires_at: "2026-11-13T10:00:00Z", status: "sent" };
const mark = (extension: string | null, loop: string | null) => {
  const root = document.documentElement;
  for (const [name, value] of [["data-beacon-extension", extension], ["data-beacon-loop", loop]] as const) {
    if (value === null) root.removeAttribute(name);
    else root.setAttribute(name, value);
  }
};
/** jsdom's postMessage carries no source or origin, so a message from the bridge is delivered as the browser would: from this window, on this origin. */
const deliver = (data: object, origin: string = window.location.origin) => window.dispatchEvent(new MessageEvent("message", { data, source: window, origin }));
/** What the bridge does: answers an expect message on this window. */
const bridgeAnswers = (reply: (message: { id: string }) => object | null) => {
  const listener = (event: MessageEvent) => {
    if (event.data?.type !== "expect") return;
    const answer = reply(event.data);
    if (answer) deliver({ beacon: "watchtower", v: 1, reply_to: event.data.id, ...answer });
  };
  window.addEventListener("message", listener);
  return () => window.removeEventListener("message", listener);
};

describe("the page's side of the loop", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.make.mockResolvedValue(EXPECTATION);
    api.sent.mockResolvedValue(undefined);
    api.acked.mockResolvedValue({});
    api.unreachable.mockResolvedValue({});
    mark(null, null);
  });
  afterEach(() => vi.useRealTimers());

  it("compares versions by number and needs 0.4.9 and the loop flag", () => {
    expect(compareVersions("0.10.0", "0.9.0")).toBe(1);
    expect(compareVersions("0.4.9", "0.4.9")).toBe(0);
    expect(compareVersions("0.4.8", "0.4.9")).toBe(-1);
    for (const [extension, loop, wanted] of [["watchtower/0.4.9", "1", true], ["watchtower/0.5.0", "1", true], ["watchtower/0.4.8", "1", false], ["watchtower/0.4.9", null, false], ["watchtower/0.4.9", "0", false], [null, "1", false], ["other/1.0.0", "1", false]] as const) {
      mark(extension, loop);
      expect(loopAvailable()).toBe(wanted);
    }
  });

  it("does nothing when the loop is not available: nothing is created, posted or said", async () => {
    mark("watchtower/0.4.8", "1");
    const posted = vi.spyOn(window, "postMessage");
    await expectInWatchtower({ id: "d1" });
    expect(posted).not.toHaveBeenCalled();
    posted.mockRestore();
    expect(api.make).not.toHaveBeenCalled();
    expect(api.success).not.toHaveBeenCalled();
    expect(api.message).not.toHaveBeenCalled();
  });

  it("creates the expectation, posts only ids and the address, and reports the ack within 2 seconds", async () => {
    mark("watchtower/0.4.9", "1");
    let seen: Record<string, unknown> | null = null;
    const stop = bridgeAnswers((message) => {
      seen = message as Record<string, unknown>;
      return { type: "expect_ack", ok: true, version: "0.4.9", queued: 3 };
    });
    await expectInWatchtower({ id: "d1" });
    stop();
    expect(api.make).toHaveBeenCalledWith({ draft_id: "d1" });
    expect(seen).toMatchObject({ beacon: "watchtower", v: 1, type: "expect", expectation: { id: "x1", draft_id: "d1", kind: "connect", address: "/in/dana", created_at: EXPECTATION.created_at, expires_at: EXPECTATION.expires_at } });
    expect(Object.keys((seen as unknown as { expectation: object }).expectation).sort()).toEqual(["address", "created_at", "draft_id", "expires_at", "id", "kind"]);
    expect(api.sent).toHaveBeenCalledWith("x1");
    expect(api.acked).toHaveBeenCalledWith("x1", { version: "0.4.9", queued: 3 });
    expect(api.success).toHaveBeenCalledWith("Watchtower has it");
    expect(api.unreachable).not.toHaveBeenCalled();
  });

  it("says it plainly and reports unreachable when nothing answers in 2 seconds", async () => {
    vi.useFakeTimers();
    mark("watchtower/0.4.9", "1");
    const done = expectInWatchtower({ id: "d1" });
    await vi.advanceTimersByTimeAsync(ACK_WAIT_MS + 50);
    await done;
    expect(api.unreachable).toHaveBeenCalledWith("x1");
    expect(api.acked).not.toHaveBeenCalled();
    expect(api.message).toHaveBeenCalledWith("Watchtower isn't running in this browser: it will still check your LinkedIn reads");
  });

  it("ignores an answer to another message and one from another origin", async () => {
    vi.useFakeTimers();
    const pending = postExpectation(EXPECTATION);
    deliver({ beacon: "watchtower", v: 1, reply_to: "someone-else", type: "expect_ack", ok: true });
    await vi.advanceTimersByTimeAsync(ACK_WAIT_MS + 50);
    expect(await pending).toBeNull();
    const asked = vi.spyOn(window, "postMessage");
    const foreign = postExpectation(EXPECTATION);
    const id = (asked.mock.calls[asked.mock.calls.length - 1][0] as { id: string }).id;
    deliver({ beacon: "watchtower", v: 1, reply_to: id, type: "expect_ack", ok: true }, "https://evil.example");
    await vi.advanceTimersByTimeAsync(ACK_WAIT_MS + 50);
    expect(await foreign).toBeNull();
    asked.mockRestore();
  });

  it("never throws into the action: a refused expectation, a failing report or a broken post are all quiet", async () => {
    mark("watchtower/0.4.9", "1");
    api.make.mockRejectedValueOnce(new Error("422 no address"));
    await expect(expectInWatchtower({ id: "d1" })).resolves.toBeUndefined();
    expect(api.success).not.toHaveBeenCalled();
    expect(api.message).not.toHaveBeenCalled();
    api.sent.mockRejectedValue(new Error("down"));
    api.acked.mockRejectedValue(new Error("down"));
    const stop = bridgeAnswers(() => ({ type: "expect_ack", ok: true, version: "0.4.9", queued: 0 }));
    await expect(expectInWatchtower({ id: "d1" })).resolves.toBeUndefined();
    stop();
    const blocked = vi.spyOn(window, "postMessage").mockImplementation(() => {
      throw new Error("blocked");
    });
    api.make.mockResolvedValue(EXPECTATION);
    await expect(expectInWatchtower({ id: "d1" })).resolves.toBeUndefined();
    blocked.mockRestore();
  });

  it("hears expect_closed from the bridge only", async () => {
    const closed = vi.fn();
    const stop = onExpectClosed(closed);
    deliver({ beacon: "watchtower", v: 1, type: "expect_closed", expectation_id: "x9" });
    deliver({ beacon: "other", v: 1, type: "expect_closed", expectation_id: "x8" });
    deliver({ beacon: "watchtower", v: 1, type: "expect_closed", expectation_id: "x7" }, "https://evil.example");
    stop();
    expect(closed).toHaveBeenCalledTimes(1);
    expect(closed).toHaveBeenCalledWith("x9");
  });
});

describe("the three-hop line", () => {
  const AT = "2026-11-12T10:00:00Z";
  const line = (loop: object | null, channel = "linkedin_connect") => render(<LoopLine item={{ channel, loop }} />);

  it("shows nothing for a step with no expectation", () => {
    const { container } = line(null);
    expect(container).toBeEmptyDOMElement();
  });

  it("all three done: no warning", () => {
    line({ status: "closed", acked_at: AT, observed_at: AT, confirmed_at: AT, closed_at: AT });
    expect(screen.getByLabelText("Watchtower loop")).toHaveTextContent("CRM to Watchtower: received ✓ / Watchtower saw it ✓ / CRM confirmed ✓");
  });

  it("says Watchtower did not answer when the ack never came", () => {
    line({ status: "unreachable" });
    expect(screen.getByText(/CRM to Watchtower: Watchtower did not answer/)).toHaveClass("text-warning");
    expect(screen.getByLabelText("Watchtower loop")).toHaveTextContent("Watchtower saw it / CRM confirmed");
  });

  it("highlights the first hop not done: Watchtower has not seen it yet, then waiting for the CRM", () => {
    expect(hopsOf({ status: "acked", acked_at: AT }, 24).map((hop) => hop.state)).toEqual(["ok", "warn", "later"]);
    line({ status: "acked", acked_at: AT });
    expect(screen.getByText(/Watchtower saw it: Watchtower has not seen it yet/)).toHaveClass("text-warning");
    expect(hopsOf({ status: "observed", acked_at: AT, observed_at: AT }, 24).map((hop) => hop.reason)[2]).toBe("waiting for the CRM to confirm");
  });

  it("an expired one says how long it waited, by kind of step", () => {
    line({ status: "expired", acked_at: AT }, "linkedin_message");
    expect(screen.getByText(/expired: not seen in 72 h/)).toBeInTheDocument();
  });
});
