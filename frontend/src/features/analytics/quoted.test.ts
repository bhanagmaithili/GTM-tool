import { describe, expect, it } from "vitest";

import { cutQuoted, ended } from "./quoted";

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

  it("cuts a sign-off when no sentence follows it, and keeps a Thanks in the middle of what they wrote", () => {
    const middle = "Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?\n\nBest regards,\nPat Lee\nVP Delivery\nAcme Corp";
    expect(cutQuoted(middle)).toEqual({ shown: "Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?", cut: true });
    expect(cutQuoted("Thank you\nI will send the contract tomorrow morning and we can sign by Friday.")).toEqual({ shown: "Thank you\nI will send the contract tomorrow morning and we can sign by Friday.", cut: false });
    expect(cutQuoted("Sounds good.\n\nThanks,\nPat")).toEqual({ shown: "Sounds good.", cut: true });
    expect(cutQuoted("Agreed.\nRegards\nOn Tue, 9 Sep 2026 at 10:00, Sam <sam@beacon.li> wrote:\n> Hi").shown).toBe("Agreed.");
  });

  // Synthetic names, titles and addresses only.
  const SIGNATURE = "Jordan Example\nVice President of Operations at Sample Holdings Limited\nA 100 Example Street, Suite 200, Sampletown, ST 00000";

  it("cuts a name-only signature and a name with a title and an address, however long the block", () => {
    expect(cutQuoted("no thanks\n\nJordan Example", "Jordan Example")).toEqual({ shown: "no thanks", cut: true });
    expect(cutQuoted(`no thanks\n${SIGNATURE}`)).toEqual({ shown: "no thanks", cut: true });
    const long = `no thanks\n\n${SIGNATURE}\nTel: +1 555 0100 | jordan@example.test\nwww.sample.example\nSampletown office, 3rd Floor`;
    expect(cutQuoted(long).shown).toBe("no thanks");
    expect(cutQuoted(long).shown).not.toMatch(/Example Street|555|Suite/);
  });

  it("cuts before the sign-off opener, with the whole signature after it (Sanity 68)", () => {
    const reply = `Thanks, but I am not interested.\n\nRegards,\n${SIGNATURE}\n\nCONFIDENTIALITY NOTICE: this e-mail is intended only for the addressee.`;
    expect(cutQuoted(reply)).toEqual({ shown: "Thanks, but I am not interested.", cut: true });
    expect(cutQuoted("Thanks, but I am not interested.\nRegards,\nJordan Example")).toEqual({ shown: "Thanks, but I am not interested.", cut: true });
  });

  it("keeps a Thanks in the middle that is followed by real sentences, and a plain two-word line that is not a signature", () => {
    const middle = "Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?\nI will bring our counsel.\n\nCONFIDENTIALITY NOTICE: this e-mail is intended only for the addressee.";
    expect(cutQuoted(middle).shown).toBe("Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?\nI will bring our counsel.");
    // A short capitalised line with ordinary words under it is the message, not a name.
    expect(cutQuoted("Hi Sam,\n\nGreat Idea\nLet's do it and talk Monday")).toEqual({ shown: "Hi Sam,\n\nGreat Idea\nLet's do it and talk Monday", cut: false });
  });

  it("never leaves a street address or a phone number at the end of the preview", () => {
    const shown = cutQuoted("Please call me.\n100 Example Street, Suite 200, Sampletown, ST 00000").shown;
    expect(shown).toBe("Please call me.");
    expect(cutQuoted("Please call me.\n+1 555 0100").shown).toBe("Please call me.");
  });

  it("ends the shown words in exactly one ellipsis, never four dots", () => {
    expect(ended("I would love your feedback....")).toBe("I would love your feedback…");
    expect(ended("I would love your feedback...…")).toBe("I would love your feedback…");
    expect(ended("Sounds good.")).toBe("Sounds good.");
    const clipped = ended(`${"word ".repeat(200)}ends here....`);
    expect(clipped.endsWith("…") && !clipped.endsWith("……") && !clipped.endsWith("...")).toBe(true);
    expect(clipped.length).toBeLessThanOrEqual(601);
  });

  it("cuts the exact shape of regression 69: message, name, title, address, phone, with no footer after it", () => {
    const tail = "Jordan Example\nVice President of Operations at Sample Holdings Limited\nA 100 Example Street, Suite 200, Sampletown, ST 00000\nT +1 555 0100";
    // name-only start, no sign-off, no quote or footer after the block
    expect(cutQuoted(`no thanks\n${tail}`)).toEqual({ shown: "no thanks", cut: true });
    expect(cutQuoted(`no thanks\n\n${tail}`)).toEqual({ shown: "no thanks", cut: true });
    // sign-off start, same block to the end of the text
    expect(cutQuoted(`no thanks\n\nRegards,\n${tail}`)).toEqual({ shown: "no thanks", cut: true });
    // ten non-sentence lines to the end are one block
    const ten = Array.from({ length: 10 }, (_, n) => `Sample Office ${n + 1}, 100 Example Street`).join("\n");
    expect(cutQuoted(`no thanks\n${tail}\n${ten}`).shown).toBe("no thanks");
    // and nothing of the block is in the preview
    expect(cutQuoted(`no thanks\n${tail}`).shown).not.toMatch(/Example|555|Vice President/);
  });

  it("cuts a last line that is only a name when it is the sender's or follows a sign-off, and keeps any other short capitalised last line", () => {
    // Not a name we know: part of the message.
    expect(cutQuoted("Yes\n\nCall Me Tomorrow")).toEqual({ shown: "Yes\n\nCall Me Tomorrow", cut: false });
    expect(cutQuoted("Yes\n\nCall Me Tomorrow", "Pat Lee")).toEqual({ shown: "Yes\n\nCall Me Tomorrow", cut: false });
    // A sign-off word right above it: a closing.
    expect(cutQuoted("Thanks\n\nPat Lee")).toEqual({ shown: "Thanks", cut: true });
    expect(cutQuoted("Sounds good\nThanks\nPat Lee").shown).toBe("Sounds good");
    // The sender's own name alone, from the row.
    expect(cutQuoted("no thanks\n\nPat Lee", "Pat Lee")).toEqual({ shown: "no thanks", cut: true });
    expect(cutQuoted("no thanks\n\nP. Lee", "Pat Lee")).toEqual({ shown: "no thanks", cut: true });
    expect(cutQuoted("no thanks\n\nPat Lee", "Sam Other")).toEqual({ shown: "no thanks\n\nPat Lee", cut: false });
    // With a signature block under it, a name is still a name (the evidence is the block).
    expect(cutQuoted("no thanks\n\nJordan Example\nVice President of Operations at Sample Holdings Limited").shown).toBe("no thanks");
  });
});
