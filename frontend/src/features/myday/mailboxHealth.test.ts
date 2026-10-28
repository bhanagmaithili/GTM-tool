import { describe, expect, it } from "vitest";

import type { Mailbox } from "@/shared/api/generated/model";
import { nudgeFor } from "./mailboxHealth";

const box = (address: string, state: Mailbox["state"]): Mailbox => ({
  id: address,
  address,
  state,
  primary: false,
  last_synced_at: null,
  history_done: true,
  last_error: null,
  connected_at: null,
});

describe("nudgeFor", () => {
  it("says nothing while the mailboxes sync", () => {
    expect(nudgeFor(undefined)).toBeNull();
    expect(nudgeFor({ state: "ok", mailboxes: [box("sam@beacon.li", "connected")] })).toBeNull();
  });

  it("asks someone with no mailbox to connect one", () => {
    expect(nudgeFor({ state: "none", mailboxes: [] })).toMatchObject({ title: "Connect your Gmail", action: "Connect Gmail" });
  });

  it("names the mailboxes that stopped syncing", () => {
    const nudge = nudgeFor({ state: "attention", mailboxes: [box("sam@beacon.li", "connected"), box("sam@beaconli.com", "reconnect")] });
    expect(nudge).toMatchObject({ title: "sam@beaconli.com isn't syncing", action: "Fix it" });
  });
});
