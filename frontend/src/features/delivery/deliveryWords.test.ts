import { describe, expect, it } from "vitest";

import { deliveryLine } from "./deliveryWords";

const now = new Date(2026, 10, 3, 9, 0);
const at = (hour: number, minute = 0) => new Date(2026, 10, 3, hour, minute).toISOString();

describe("a step's delivery status in words", () => {
  it("says when an email goes, on the rep's clock", () => {
    expect(deliveryLine({ state: "queued", channel: "email", at: at(9, 5) }, now)).toBe("Goes out at 9:05 am (your time).");
  });

  it("says why a LinkedIn step is waiting", () => {
    expect(deliveryLine({ state: "queued", channel: "linkedin_connect" }, now)).toBe("Send it on LinkedIn yourself, then press Mark sent. Watchtower checks that it went.");
    expect(deliveryLine({ state: "queued", channel: "linkedin_connect", reason: "Today's LinkedIn limit is used up. Goes tomorrow." }, now)).toContain("limit is used up");
  });

  it("says when it tries again, and which try that is", () => {
    expect(deliveryLine({ state: "retrying", channel: "linkedin_connect", reason: "LinkedIn's page didn't behave as expected.", next_attempt_at: at(16, 10), attempt: 1, attempts_max: 3 }, now)).toBe("Didn't go: LinkedIn's page didn't behave as expected. Trying again at 4:10 pm (attempt 2 of 3).");
  });

  it("says how it went and from where", () => {
    expect(deliveryLine({ state: "sent", channel: "email", at: at(15, 12), inbox_email: "jacob@beaconli.com" }, now)).toBe("Sent 3:12 pm from jacob@beaconli.com.");
    expect(deliveryLine({ state: "sent", channel: "linkedin_connect", at: at(15, 12) }, now)).toBe("Sent 3:12 pm on LinkedIn.");
    expect(deliveryLine({ state: "sent", channel: "linkedin_connect", at: at(15, 12), reason: "Already invited earlier; nothing new sent." }, now)).toContain("Already invited earlier");
    expect(deliveryLine({ state: "done_by_hand", channel: "linkedin_task", at: at(14, 40) }, now)).toBe("Done by hand 2:40 pm");
  });

  it("says the reason when it needs them, never a code", () => {
    expect(deliveryLine({ state: "needs_you", channel: "linkedin_connect", reason: "LinkedIn profile not found. Check the LinkedIn link on the prospect." }, now)).toContain("profile not found");
  });
});
