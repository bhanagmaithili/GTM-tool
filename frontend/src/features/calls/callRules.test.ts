import { describe, expect, it } from "vitest";

import type { PicklistOption } from "@/shared/api/generated/model";
import { callSummary, defaultFollowUp, fromLocalInput, groupDispositions, needsFollowUp, sequenceStatusAfterEmail, statusAfterCall, suggestedOutcome, WRONG_NUMBER } from "./callRules";

const option = (value: string, flags: Record<string, boolean> = {}): PicklistOption => ({ value, label: value, color: "gray", hint: null, flags });

const DISPOSITIONS = [
  option("demo", { positive: true, spoke: true, books_meeting: true, status_meeting_booked: true }),
  option("callback", { callback: true, follow_up: true, status_reach_out_later: true }),
  option("referral", { spoke: true, status_in_progress: true }),
  option("dnc", { negative: true, spoke: true, status_dnd: true }),
  option("no_answer", { no_contact: true, status_reach_out_later: true }),
  option("hang_up", { no_contact: true }),
];

describe("call rules", () => {
  it("groups dispositions for the picker and numbers them in reading order", () => {
    const groups = groupDispositions(DISPOSITIONS);
    expect(groups.map((g) => g.label)).toEqual(["Positive", "Follow-up", "Negative", "No contact"]);
    expect(groups.flatMap((g) => g.options.map(({ option: o, key }) => `${key}:${o.value}`))).toEqual([
      "1:demo",
      "2:callback",
      "3:referral",
      "4:dnc",
      "5:no_answer",
      "6:hang_up",
    ]);
  });

  it("suggests what happened on the line from the disposition", () => {
    expect(suggestedOutcome(DISPOSITIONS, "callback")).toBe("callback");
    expect(suggestedOutcome(DISPOSITIONS, "demo")).toBe("connected");
    expect(suggestedOutcome(DISPOSITIONS, "hang_up")).toBe("attempted");
    expect(needsFollowUp(DISPOSITIONS, "callback")).toBe(true);
    expect(needsFollowUp(DISPOSITIONS, "demo")).toBe(false);
  });

  it("never moves a status on a wrong number, even when an older setting says DND", () => {
    const old = [{ value: WRONG_NUMBER, label: "Invalid Number/Wrong Number", color: "red" as const, flags: { status_dnd: true, no_contact: true } }];
    expect(statusAfterCall(old, WRONG_NUMBER, "in_progress")).toBeUndefined();
    expect(statusAfterCall(old, WRONG_NUMBER, null)).toBeUndefined();
  });

  it("never downgrades a booked meeting, and lets a hard no move only to a booking", () => {
    expect(statusAfterCall(DISPOSITIONS, "referral", "cold")).toBe("in_progress");
    expect(statusAfterCall(DISPOSITIONS, "no_answer", "meeting_booked")).toBeUndefined();
    expect(statusAfterCall(DISPOSITIONS, "referral", "dnd")).toBeUndefined();
    expect(statusAfterCall(DISPOSITIONS, "demo", "not_interested")).toBe("meeting_booked");
    expect(statusAfterCall(DISPOSITIONS, "hang_up", "cold")).toBeUndefined();
    expect(statusAfterCall(DISPOSITIONS, "referral", "in_progress")).toBeUndefined();
  });

  it("moves the sequence on a logged email as the classic email lane did", () => {
    expect(sequenceStatusAfterEmail("sent", null)).toBe("sent");
    expect(sequenceStatusAfterEmail("no_response", "ready")).toBe("sent");
    expect(sequenceStatusAfterEmail("sent", "replied")).toBeUndefined();
    expect(sequenceStatusAfterEmail("replied", "sent")).toBe("replied");
    expect(sequenceStatusAfterEmail("replied", "not_interested")).toBeUndefined();
    expect(sequenceStatusAfterEmail("meeting_booked", "not_interested")).toBe("meeting_booked");
  });

  it("defaults the follow-up to tomorrow at the rep's hour, and reads it back as an instant", () => {
    expect(defaultFollowUp(10, new Date(2026, 9, 27, 15, 30))).toBe("2026-10-28T10:00");
    expect(fromLocalInput("2026-10-28T10:00")).toBe(new Date(2026, 9, 28, 10, 0).toISOString());
    expect(fromLocalInput("")).toBeNull();
    expect(callSummary("Referral", "Ana Ruiz", "  ask Bo  ")).toBe("Referral call with Ana Ruiz: ask Bo");
  });
});
