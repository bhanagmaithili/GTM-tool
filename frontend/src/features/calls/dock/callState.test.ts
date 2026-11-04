import { describe, expect, it } from "vitest";

import { sameNumber } from "./bridge";
import { IDLE, clock, nextCall } from "./callState";

describe("the docked phone's call state", () => {
  it("rings, answers and ends an outgoing call", () => {
    const ringing = nextCall(IDLE, { type: "outgoing_call", to: "+442079460001" }, 0);
    expect(ringing).toMatchObject({ status: "ringing", number: "+442079460001", incoming: false });
    const answered = nextCall(ringing, { type: "outgoing_answered" }, 5000);
    expect(answered).toMatchObject({ status: "answered", startedAt: 5000 });
    expect(nextCall(answered, { type: "call_ended" }, 9000).status).toBe("ended");
  });
  it("answers or ends an incoming call on the statuses Aircall really sends", () => {
    const ringing = nextCall(IDLE, { type: "incoming_call", from: "+15125550100" }, 0);
    expect(nextCall(ringing, { type: "call_end_ringtone", answer_status: "answered" }, 1).status).toBe("answered");
    expect(nextCall(ringing, { type: "call_end_ringtone", answer_status: "refused" }, 1).status).toBe("ended");
    expect(nextCall(ringing, { type: "call_end_ringtone", answer_status: "no_answer" }, 1).status).toBe("ringing");
  });
  it("resets only an ended call, so a new call isn't wiped by the old one's reset", () => {
    expect(nextCall({ ...IDLE, status: "ended" }, { type: "reset" }, 0)).toEqual(IDLE);
    const ringing = nextCall(IDLE, { type: "outgoing_call", to: "+1" }, 0);
    expect(nextCall(ringing, { type: "reset" }, 0)).toBe(ringing);
  });
  it("shows minutes and seconds, and matches numbers however they're written", () => {
    expect(clock(75)).toBe("01:15");
    expect(sameNumber("+44 20 7946 0001", "442079460001")).toBe(true);
    expect(sameNumber("+44 20 7946 0001", "+44 20 7946 0002")).toBe(false);
  });
});
