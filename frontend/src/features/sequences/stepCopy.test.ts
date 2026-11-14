import { describe, expect, it } from "vitest";

import { daysText, effectiveRules, joinWith } from "./rules";
import { chips, dayNumbers, detailText, newStep, problemsOf, repliesInThread, timingText, typeText, unknownFields } from "./stepCopy";

describe("timing", () => {
  it("reads each card's wait in words", () => {
    expect(timingText({ wait_amount: 0, wait_unit: "business_days" }, 0)).toBe("Right away");
    expect(timingText({ wait_amount: 0, wait_unit: "business_days" }, 2)).toBe("Straight after step 2");
    expect(timingText({ wait_amount: 2, wait_unit: "business_days" }, 1)).toBe("2 business days later");
    expect(timingText({ wait_amount: 1, wait_unit: "hours" }, 1)).toBe("1 hour later");
  });

  it("counts the day each step lands on, hours rolling into days", () => {
    expect(
      dayNumbers([
        { wait_amount: 0, wait_unit: "business_days" },
        { wait_amount: 2, wait_unit: "business_days" },
        { wait_amount: 12, wait_unit: "hours" },
        { wait_amount: 12, wait_unit: "hours" },
        { wait_amount: 0, wait_unit: "business_days" },
      ]),
    ).toEqual([1, 3, 3, 4, 4]);
  });
});

describe("the card's words", () => {
  const first = { kind: "email" as const, email_mode: "auto" as const, subject: "Hello {{company}}", body: "Hi" };
  const second = { kind: "email" as const, email_mode: "review" as const, subject: "", body: "Again", thread_reply: true };

  it("says how an email sends and whether it replies in the thread", () => {
    expect(typeText(first)).toBe("Email from your Gmail · sends on its own");
    expect(typeText(second)).toBe("Email you check before it sends");
    expect(detailText([first, second], 0)).toBe("“Hello {{company}}”");
    expect(detailText([first, second], 1)).toBe("Replies in the same thread");
  });

  it("starts a new thread only when asked to and given a subject", () => {
    const own = { ...second, subject: "New topic", thread_reply: false };
    expect(repliesInThread([first, own], 1)).toBe(false);
    expect(repliesInThread([first, { ...own, subject: "" }], 1)).toBe(true);
    expect(repliesInThread([own], 0)).toBe(false);
  });

  it("shows only what isn't the default", () => {
    expect(chips({ kind: "call", condition: "has_phone" })).toEqual(["Only if they have a phone number"]);
    expect(chips({ ...first, ai_instructions: "Be brief", variant_b: { subject: "B", body: "B" } })).toEqual(["Zippy writes it for each person", "Testing two versions"]);
    expect(chips({ kind: "task", title: "Research" })).toEqual([]);
  });
});

describe("what stops a draft going live", () => {
  it("matches the server's rules", () => {
    expect(
      problemsOf([
        { kind: "email", subject: "", body: "" },
        { kind: "email", subject: "", body: "Hi {{nickname}}" },
        { kind: "instantly" },
        { kind: "call", title: "Call" },
      ]),
    ).toEqual([
      ["Write the email, or let Zippy write it for each person.", "The first email needs a subject."],
      ["Unknown field: {{nickname}}."],
      ["Pick the Instantly campaign."],
      [],
    ]);
  });

  it("takes three AI pieces a step at most, with a real instruction, and none in the subject", () => {
    const piece = "{{ai: one sentence about their recent work}}";
    expect(problemsOf([{ kind: "email", subject: "Hi", body: `Hi {{first_name}}, ${piece}` }])).toEqual([[]]);
    expect(problemsOf([{ kind: "email", subject: "Hi", body: [piece, piece, piece, piece].join(" ") }])[0]).toEqual(["A step can have 3 AI pieces at most; this has 4."]);
    expect(problemsOf([{ kind: "email", subject: piece, body: "Hi" }])[0]).toEqual(["An AI piece goes in the body, not in the subject or a test B."]);
    expect(problemsOf([{ kind: "linkedin", ai_draft: false, notes: "Hi {{ai: x}}" }])[0][0]).toMatch(/5 to 200 characters/);
  });

  it("lets Zippy's notes stand in for the words", () => {
    expect(problemsOf([{ kind: "email", subject: "Hi", body: "", ai_instructions: "Short and warm" }])).toEqual([[]]);
  });

  it("knows the fields", () => {
    expect(unknownFields("{{ first_name }} {{Company}} {{nope}}", "{{nope}} {{other}}")).toEqual(["nope", "other"]);
  });
});

describe("new steps", () => {
  it("come with sensible defaults", () => {
    expect(newStep("email", 0)).toMatchObject({ kind: "email", email_mode: "auto", wait_amount: 0, subject: "", body: "" });
    expect(newStep("review", 3)).toMatchObject({ kind: "email", email_mode: "review", wait_amount: 2, wait_unit: "business_days" });
    expect(newStep("call", 1)).toMatchObject({ kind: "call", condition: "has_phone", title: "Call {{first_name}}" });
    expect(newStep("whatsapp", 1).condition).toBe("has_phone");
    expect(newStep("instantly", 1).kind).toBe("instantly");
    expect(newStep("task", 1).key).not.toBe(newStep("task", 1).key);
  });
});

describe("rules in words", () => {
  it("reads sending days", () => {
    expect(daysText([0, 1, 2, 3, 4])).toBe("Mon–Fri");
    expect(daysText([0, 2, 4])).toBe("Mon, Wed and Fri");
    expect(daysText([5, 6])).toBe("Sat and Sun");
    expect(daysText([0, 1, 2, 3, 4, 5, 6])).toBe("every day");
    expect(joinWith(["a", "b", "c"], "or")).toBe("a, b or c");
  });

  it("lets a sequence's own rules win over the workspace's", () => {
    const workspace = { window_start: "08:00", window_end: "18:00", days: [0, 1, 2, 3], reply_scope: "company" } as Parameters<typeof effectiveRules>[1];
    expect(effectiveRules({ window_start: "10:00", window_end: "12:00", stop_on_deal: false }, workspace)).toMatchObject({
      start: "10:00",
      end: "12:00",
      days: [0, 1, 2, 3],
      company: true,
      meeting: true,
      deal: false,
    });
  });
});
