import { describe, expect, it } from "vitest";

import { newStep, REVIEWED_CHOICES, typeText } from "./stepCopy";

describe("a reviewed campaign's steps", () => {
  it("offers nothing that sends on its own or hands off to Instantly", () => {
    expect(REVIEWED_CHOICES.map((choice) => choice.id)).toEqual(["email", "call", "connect", "linkedin", "whatsapp", "imessage", "video_pitch", "task"]);
  });

  it("drafts an email for the rep to check, from an outreach inbox", () => {
    expect(newStep("email", 1, true)).toMatchObject({ kind: "email", ai_draft: true, email_mode: "review", send_via: "gmail_api", wait_amount: 2 });
  });

  it("knows a connection request from a message, and only messages who's connected", () => {
    expect(newStep("connect", 0, true)).toMatchObject({ kind: "linkedin", linkedin_category: "connection", condition: null, ai_draft: true });
    expect(newStep("linkedin", 1, true)).toMatchObject({ kind: "linkedin", linkedin_category: "dm", condition: "linkedin_connected", ai_draft: true });
  });

  it("reads as what it is", () => {
    expect(typeText(newStep("email", 0, true))).toBe("Email, drafted for you to check");
    expect(typeText(newStep("connect", 0, true))).toBe("LinkedIn connect, drafted for you to check");
  });

  it("leaves a call as it was, and an older sequence's steps alone", () => {
    expect(newStep("call", 0, true)).toMatchObject({ kind: "call", ai_draft: false, condition: "has_phone" });
    expect(newStep("email", 0)).toMatchObject({ email_mode: "auto", ai_draft: false });
  });
});
