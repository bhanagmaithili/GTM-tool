import { describe, expect, it } from "vitest";

import { emailState, historyOutcomeLabel, prospectStateLabel, roleOf } from "./agentFields";

const base = { email: "pat@acme.example", email_grade: null, email_status: "unknown", email_sendable: true, do_not_contact: false };

describe("what the page says about an email", () => {
  it("counts an existing email with no grade as B, and says it can be emailed", () => {
    const state = emailState(base);
    expect(state.label).toBe("Grade B");
    expect(state.hint).toContain("counts as B");
    expect(state.sendable).toBe(true);
  });

  it("says do not send for a low grade, including a found email stored as C", () => {
    const state = emailState({ ...base, email_grade: "C", email_sendable: false });
    expect(state.label).toBe("Grade C");
    expect(state.hint).toMatch(/do not send/i);
    expect(state.sendable).toBe(false);
  });

  it("shows a real grade as it is", () => {
    expect(emailState({ ...base, email_grade: "A" }).label).toBe("Grade A");
  });

  it("puts what stops a send ahead of the grade", () => {
    expect(emailState({ ...base, email_grade: "A", do_not_contact: true, email_sendable: false }).label).toBe("Do not contact");
    expect(emailState({ ...base, email_grade: "A", email_status: "bounced", email_sendable: false }).label).toBe("Bounced");
    expect(emailState({ ...base, email_grade: "A", email_status: "elsewhere", email_sendable: false }).label).toBe("Another company");
    expect(emailState({ ...base, email: null, email_sendable: false }).label).toBe("None");
  });
});

describe("labels", () => {
  it("names roles, states and outcomes, and hides an empty outcome", () => {
    expect(roleOf("champion")?.label).toBe("Champion");
    expect(roleOf(null)).toBeUndefined();
    expect(prospectStateLabel("pending_review")).toBe("Waiting for review");
    expect(prospectStateLabel(null)).toBe("Not prospected yet");
    expect(historyOutcomeLabel("replied_positive")).toBe("Replied, interested");
    expect(historyOutcomeLabel("none")).toBeNull();
  });
});
