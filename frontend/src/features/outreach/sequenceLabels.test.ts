import { describe, expect, it } from "vitest";

import { driveFileId } from "@/features/deals/driveLink";
import { describeDelay, sequenceProblem, splitDelay, stepLabel, toMinutes } from "./sequenceLabels";

describe("sequence helpers", () => {
  it("shows a delay in the largest unit that divides it", () => {
    expect(splitDelay(4320)).toEqual({ amount: 3, unit: "days" });
    expect(splitDelay(90)).toEqual({ amount: 90, unit: "minutes" });
    expect(splitDelay(120)).toEqual({ amount: 2, unit: "hours" });
    expect(toMinutes(2, "days")).toBe(2880);
    expect(describeDelay(0)).toBe("right away");
    expect(describeDelay(1440)).toBe("1 day");
    expect(describeDelay(180)).toBe("3 hours");
  });

  it("labels steps the way reps talk about them", () => {
    expect(stepLabel({ type: "email", send_via: "instantly" })).toBe("Email · Instantly");
    expect(stepLabel({ type: "email", send_via: "personal" })).toBe("Email · you send it");
    expect(stepLabel({ type: "linkedin", linkedin_category: "inmail" })).toBe("LinkedIn · InMail");
    expect(stepLabel({ type: "call" })).toBe("Call");
  });

  it("says what to fix before a sequence can be saved", () => {
    const email = { type: "email" as const, delay_minutes: 0, send_via: "personal" as const };
    expect(sequenceProblem("", [email])).toBe("Give the sequence a name.");
    expect(sequenceProblem("Cold", [])).toBe("Add at least one step.");
    expect(sequenceProblem("Cold", [email])).toBeNull();
    expect(sequenceProblem("Cold", [email, { type: "call", delay_minutes: 0 }])).toBe("Step 2 needs a wait after the step before it.");
    expect(sequenceProblem("Cold", [{ type: "email", delay_minutes: 0, send_via: "instantly" }])).toBe("Step 1: pick the Instantly campaign.");
    expect(sequenceProblem("Cold", [{ type: "linkedin", delay_minutes: 0, linkedin_category: null }])).toBe("Step 1: pick the kind of LinkedIn touch.");
  });

  it("reads Drive's file id from its share links", () => {
    expect(driveFileId("https://drive.google.com/file/d/1AbC_dEf-123456/view?usp=sharing")).toBe("1AbC_dEf-123456");
    expect(driveFileId("https://docs.google.com/document/d/1XyZ0987654321/edit")).toBe("1XyZ0987654321");
    expect(driveFileId("https://drive.google.com/open?id=1QwErTy12345")).toBe("1QwErTy12345");
    expect(driveFileId("https://example.com/file.pdf")).toBeNull();
  });
});
