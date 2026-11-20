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
});
