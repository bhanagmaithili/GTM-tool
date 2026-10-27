import { describe, expect, it } from "vitest";

import { guidance } from "./guidance";

const connected = { connected: true, email_address: "ana@beacon.li", backfill_completed: true, has_calendar_scope: true, last_sync_epoch: 1_700_000_000 };

describe("guidance", () => {
  it("names the one thing to do next", () => {
    expect(guidance(undefined, false).label).toBe("Not connected");
    expect(guidance({ ...connected, last_error: "invalid_grant: Token has been expired or revoked." }, false).label).toBe("Sign-in expired");
    expect(guidance({ ...connected, has_calendar_scope: false }, false).label).toBe("Calendar permission missing");
    expect(guidance({ ...connected, backfill_completed: false }, false).label).toBe("Catching up");
    expect(guidance(connected, true).label).toBe("Syncing…");
    expect(guidance(connected, false).label).toBe("Connected");
  });
});
