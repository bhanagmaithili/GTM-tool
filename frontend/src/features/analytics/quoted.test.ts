import { describe, expect, it } from "vitest";

import { cutQuoted } from "./quoted";

describe("cutQuoted", () => {
  it("cuts the older mail quoted under a reply, and leaves a plain message alone", () => {
    const reply = "Not for us, thanks.\n\nOn Tue, 9 Sep 2026 at 10:00, Sam <sam@beacon.li> wrote:\n> Hi Pat, quick question";
    expect(cutQuoted(reply)).toEqual({ shown: "Not for us, thanks.", cut: true });
    expect(cutQuoted("Sounds interesting, send details")).toEqual({ shown: "Sounds interesting, send details", cut: false });
    expect(cutQuoted("Thanks\n-----Original Message-----\nFrom: Sam").cut).toBe(true);
  });
});
