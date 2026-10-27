import { describe, expect, it } from "vitest";

import { describeSend } from "./sent";

describe("describeSend", () => {
  it("names the one person who got it", () => {
    expect(describeSend([{ to: "a@beacon.li", status: "sent" }])).toEqual({ ok: true, title: "Sent to a@beacon.li" });
  });

  it("counts partial sends and gives the first reason", () => {
    const result = describeSend([
      { to: "a@beacon.li", status: "sent" },
      { to: "b@beacon.li", status: "sent" },
      { to: "c@beacon.li", status: "failed", error: "Mailbox full" },
    ]);
    expect(result).toEqual({ ok: false, title: "Sent to 2 people; 1 not sent", detail: "Mailbox full" });
  });

  it("explains a send that reached nobody", () => {
    expect(describeSend([{ status: "not_configured", error: "Report sender Gmail account is not connected in Settings." }])).toEqual({
      ok: false,
      title: "Not sent",
      detail: "Report sender Gmail account is not connected in Settings.",
    });
    expect(describeSend(undefined).title).toBe("Nothing was sent");
  });
});
