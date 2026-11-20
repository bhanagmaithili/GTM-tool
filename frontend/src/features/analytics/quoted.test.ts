import { describe, expect, it } from "vitest";

import { cutQuoted } from "./quoted";

describe("cutQuoted", () => {
  it("cuts the older mail quoted under a reply, and leaves a plain message alone", () => {
    const reply = "Not for us, thanks.\n\nOn Tue, 9 Sep 2026 at 10:00, Sam <sam@beacon.li> wrote:\n> Hi Pat, quick question";
    expect(cutQuoted(reply)).toEqual({ shown: "Not for us, thanks.", cut: true });
    expect(cutQuoted("Sounds interesting, send details")).toEqual({ shown: "Sounds interesting, send details", cut: false });
    expect(cutQuoted("Thanks\n-----Original Message-----\nFrom: Sam").cut).toBe(true);
    expect(cutQuoted("Happy to talk Tuesday.\n\n--\nPat Lee\nVP Delivery")).toEqual({ shown: "Happy to talk Tuesday.", cut: true });
    expect(cutQuoted("Sounds good\n\nSent from my iPhone\n")).toEqual({ shown: "Sounds good", cut: true });
    expect(cutQuoted("Yes\n\nCONFIDENTIALITY NOTICE: this email is for the addressee only").cut).toBe(true);
  });

  it("cuts a sign-off only when a short signature follows, and keeps a Thanks in the middle of what they wrote", () => {
    const middle = "Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?\n\nBest regards,\nPat Lee\nVP Delivery\nAcme Corp";
    expect(cutQuoted(middle)).toEqual({ shown: "Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?", cut: true });
    expect(cutQuoted("Thank you\nI will send the contract tomorrow morning and we can sign by Friday.")).toEqual({ shown: "Thank you\nI will send the contract tomorrow morning and we can sign by Friday.", cut: false });
    expect(cutQuoted("Sounds good.\n\nThanks,\nPat")).toEqual({ shown: "Sounds good.", cut: true });
    expect(cutQuoted("Agreed.\nRegards\nOn Tue, 9 Sep 2026 at 10:00, Sam <sam@beacon.li> wrote:\n> Hi").shown).toBe("Agreed.");
  });
});
