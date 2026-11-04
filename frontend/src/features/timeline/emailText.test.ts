import { describe, expect, it } from "vitest";

import { splitQuoted } from "./emailText";

describe("splitQuoted", () => {
  it("keeps the sender's words and folds a Gmail reply's history", () => {
    expect(splitQuoted("Sounds good.\nThanks\n\nOn Mon, 3 Nov 2026 at 10:02, Ada <ada@x.com> wrote:\n> Shall we meet?")).toEqual({
      text: "Sounds good.\nThanks",
      quoted: "On Mon, 3 Nov 2026 at 10:02, Ada <ada@x.com> wrote:\n> Shall we meet?",
    });
  });

  it("finds a header that wraps onto a second line", () => {
    expect(splitQuoted("Yes\n\nOn Mon, 3 Nov 2026 at 10:02, Ada Lovelace <ada@x.com>\nwrote:\n> Shall we?").text).toBe("Yes");
  });

  it("finds Outlook's From and Sent block and a forward", () => {
    expect(splitQuoted("See below\n________________________________\nFrom: Ada\nSent: Monday\nOld").text).toBe("See below");
    expect(splitQuoted("FYI\nFrom: Ada <ada@x.com>\nSent: Monday\nSubject: Hi\nOld").text).toBe("FYI");
    expect(splitQuoted("FYI\n---------- Forwarded message ---------\nFrom: Ada").text).toBe("FYI");
  });

  it("leaves an email with no history, or one that's only history, whole", () => {
    expect(splitQuoted("Just this.\nFrom: me, with love")).toEqual({ text: "Just this.\nFrom: me, with love", quoted: "" });
    expect(splitQuoted("> all quoted\n> still quoted")).toEqual({ text: "> all quoted\n> still quoted", quoted: "" });
  });
});
