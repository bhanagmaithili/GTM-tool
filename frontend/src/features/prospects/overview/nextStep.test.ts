import { describe, expect, it } from "vitest";

import { primaryAction, type NowInput } from "./nextStep";

const base: NowInput = { dnc: false, canCall: true, canEdit: true, isOwner: true, reviewer: false, hasPhone: true, pendingReview: false, followupDue: false, inSequence: false, canEnroll: true, calls: 0 };

describe("the one main button", () => {
  it("offers nothing for someone who mustn't be contacted", () => {
    expect(primaryAction({ ...base, dnc: true, followupDue: true })).toBeNull();
  });

  it("asks a reviewer to answer first", () => {
    expect(primaryAction({ ...base, pendingReview: true, reviewer: true, followupDue: true })).toEqual({ kind: "review" });
  });

  it("puts a follow-up that's due ahead of a step", () => {
    expect(primaryAction({ ...base, followupDue: true, dueStep: { taskId: "t", channel: "call" } })).toEqual({ kind: "call", label: "Call: follow-up due" });
  });

  it("does the step that's due", () => {
    expect(primaryAction({ ...base, dueStep: { taskId: "t", channel: "linkedin" } })).toEqual({ kind: "step", taskId: "t", channel: "linkedin" });
  });

  it("calls someone never called", () => {
    expect(primaryAction(base)).toEqual({ kind: "call", label: "Call" });
  });

  it("suggests a sequence once they've been called, unless they're still waiting for review", () => {
    expect(primaryAction({ ...base, calls: 2 })).toEqual({ kind: "sequence" });
    expect(primaryAction({ ...base, calls: 2, pendingReview: true })).toEqual({ kind: "call", label: "Call again" });
  });

  it("calls again when there's nothing else to start", () => {
    expect(primaryAction({ ...base, calls: 2, inSequence: true })).toEqual({ kind: "call", label: "Call again" });
  });

  it("falls back to a comment, then nothing", () => {
    expect(primaryAction({ ...base, hasPhone: false, inSequence: true })).toEqual({ kind: "comment" });
    expect(primaryAction({ ...base, hasPhone: false, inSequence: true, canEdit: false })).toBeNull();
  });
});
