import { describe, expect, it } from "vitest";

import { mailboxState, personState } from "./mailboxState";

describe("mailbox states", () => {
  it("flags the mailboxes someone has to act on in red, and the ones still starting in blue", () => {
    expect(mailboxState("reconnect").tone).toBe("red");
    expect(mailboxState("error").tone).toBe("red");
    expect(mailboxState("behind").tone).toBe("amber");
    expect(mailboxState("catching_up").tone).toBe("blue");
    expect(mailboxState("connected")).toMatchObject({ tone: "green", label: "Syncing" });
  });

  it("sums a person up the way the team list sorts them", () => {
    expect(personState("none").label).toBe("Not connected");
    expect(personState("attention").tone).toBe("red");
    expect(personState("ok").tone).toBe("green");
  });
});
