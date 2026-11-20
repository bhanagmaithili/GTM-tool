import { describe, expect, it } from "vitest";

import { cutQuoted, ended, isRuleLine } from "./quoted";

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

  // Synthetic copies of the two shapes seen on live replies: invented names, phones, emails and addresses.
  const SHAPE_ONE = [
    "no thanks", "Jordan Example", "Vice President of Operations at Sample Holdings Limited",
    "A 100 Example Street, Suite 200, Sampletown, ST 00000", "P +1 555 0100 x116 <tel:+15550100>", "M +1 555 0101 <tel:+15550101>",
    "E jordan.example@sample.example <mailto:jordan.example@sample.example>", "W www.sample.example <http://www.sample.example>",
    "On Mon, Nov 9, 2026 at 10:15 AM Sam Other <sam.other@beacon.example> wrote:", "> Hi Jordan, a quick question about the pilot",
  ].join("\n");
  const SHAPE_TWO = [
    "Thanks for the update, we will look at it this week.", "", "Best,", "Alex Example (he/him/his<https://sample.example/pronouns>)| Director of Sales, Sample Group",
    "t: +91 555 0100", "e: alex@sample.example<mailto:alex@sample.example>", "[https://cdn.sample.example/logo.png]",
    "From: Sam Other <sam.other@beacon.example>", "Sent: 12 November 2026 12:51", "To: Alex Example <alex@sample.example>", "Subject: Intro",
  ].join("\n");

  it("shape one: name, title, address, phone, email and web lines, then an 'On ... wrote:' header (no sign-off word)", () => {
    expect(cutQuoted(SHAPE_ONE)).toEqual({ shown: "no thanks", cut: true });
    // the same with no quote header after the block, and with the block under a sign-off word
    expect(cutQuoted(SHAPE_ONE.split("\nOn Mon")[0] ?? "").shown).toBe("no thanks");
    expect(cutQuoted(SHAPE_ONE.replace("no thanks\n", "no thanks\n\nRegards,\n")).shown).toBe("no thanks");
    // the wrote: header broken over two lines
    expect(cutQuoted(SHAPE_ONE.replace("AM Sam Other <sam.other@beacon.example> wrote:", "AM Sam Other\n<sam.other@beacon.example> wrote:")).shown).toBe("no thanks");
  });

  it("shape two: a sign-off with a pronoun note and link and image lines, then a From:/Sent:/To: header block", () => {
    expect(cutQuoted(SHAPE_TWO)).toEqual({ shown: "Thanks for the update, we will look at it this week.", cut: true });
    expect(cutQuoted(SHAPE_TWO.replace("Best,\nAlex Example", "Best, Alex Example")).shown).toBe("Thanks for the update, we will look at it this week.");
    // a signature line may end in ">" or ")" or "x116": punctuation alone is not a sentence
    expect(cutQuoted("no thanks\n\nBest,\nAlex Example\nDirector (Sales)\nP +1 555 0100 x116\nSample Group <https://sample.example>").shown).toBe("no thanks");
  });

  it("never shows a phone, email, web address or image line, or the link noise around a name, even when the cut did not trigger", () => {
    expect(cutQuoted("Please call me.\n+1 555 0100\n[https://cdn.sample.example/logo.png]\nalex@sample.example <mailto:alex@sample.example>").shown).toBe("Please call me.");
    expect(cutQuoted("Ask Alex Example<https://sample.example/pronouns> about it").shown).toBe("Ask Alex Example about it");
    // a phone number inside a sentence is masked in the preview (Sanity 79); the whole message still has it
    expect(cutQuoted("You can reach me on +1 555 0100 after lunch")).toEqual({ shown: "You can reach me on [phone] after lunch", cut: true });
  });

  it("keeps a short 'Yes', 'Call Me Tomorrow' and a mid-message Thanks with sentences", () => {
    expect(cutQuoted("Yes\n\nCall Me Tomorrow")).toEqual({ shown: "Yes\n\nCall Me Tomorrow", cut: false });
    const middle = "Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?\nI will bring our counsel.";
    expect(cutQuoted(middle)).toEqual({ shown: middle, cut: false });
    expect(cutQuoted("Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?\n\nBest,\nAlex Example\nSample Group").shown).toBe("Hi Sam,\n\nThanks\nWe reviewed the draft and the pricing works for us. Can we move the call to Thursday?");
  });

  it("does not take a sentence that starts with a sign-off word for a sign-off", () => {
    const text = "Hi,\n\nThanks Sam, we reviewed the draft and the pricing works for us.\nSee you Thursday";
    expect(cutQuoted(text)).toEqual({ shown: text, cut: false });
  });

  it("cuts at the quote marker first, so an 'On ... wrote:' line, a From:/Sent:/To: block or a quote can never disqualify the signature above it (Sanity 70)", () => {
    const longHeader = `On Mon, Nov 9, 2026 at 10:15 AM Sam Other <sam.other@beacon.example> and a long list of other people ${"Someone Else <someone.else@sample.example>, ".repeat(8)}wrote:`;
    const signature = "Jordan Example\nVice President of Operations at Sample Holdings Limited\nA 100 Example Street, Suite 200, Sampletown, ST 00000\nP +1 555 0100 x116";
    // a very long wrote: header (over 400 characters) right under the signature, then quoted text
    expect(longHeader.length).toBeGreaterThan(400);
    expect(cutQuoted(`no thanks\n${signature}\n${longHeader}\n> Hi Jordan, we would like to discuss the pilot and the pricing this week.`)).toEqual({ shown: "no thanks", cut: true });
    // the quoted text and the header are sentence-like on purpose: still cut at the first marker
    expect(cutQuoted(`no thanks\nBest,\nAlex Example\nDirector of Sales, Sample Group\nFrom: Sam Other <sam.other@beacon.example>\nSent: 12 November 2026 12:51\nTo: Alex Example <alex@sample.example>\nSubject: We would like to discuss the pilot and the pricing this week`)).toEqual({ shown: "no thanks", cut: true });
    // a quoted block directly under a short reply (no signature at all)
    expect(cutQuoted("Yes\n> Can we talk about the pilot and the pricing this week and next?")).toEqual({ shown: "Yes", cut: true });
  });

  it("never shows the lines of a meeting invitation (Meeting ID, Passcode, Dial in by phone, Phone conference ID, Join links), cut or stripped", () => {
    const invite = "Microsoft Teams meeting\nJoin on your computer, mobile app or room device\nClick here to join the meeting\nMeeting ID: 111 222 333 444 5\nPasscode: Ab1cd2ef\nDial in by phone\n+1 555 0100,,123456789# United States\nPhone conference ID: 123 456 789#";
    expect(cutQuoted(`Happy to meet then.\n\n${invite}`)).toEqual({ shown: "Happy to meet then.", cut: true });
    // lines of an invitation that turn up without a header are stripped one by one
    expect(cutQuoted("Happy to meet then.\nPasscode: Ab1cd2ef\nDial in by phone\n+1 555 0100,,123456789# United States\nPhone conference ID: 123 456 789#").shown).toBe("Happy to meet then.");
    // an invitation-only text keeps something to show rather than going blank
    expect(cutQuoted(invite).shown.length).toBeGreaterThan(0);
  });

  it("treats calendar and out-of-office footer lines after the reply as signature noise (Sanity 75)", () => {
    expect(cutQuoted("No thanks.\nUpcoming OOO: Book time to meet with me\nWorking hours: PST (UTC-8)")).toEqual({ shown: "No thanks.", cut: true });
    expect(cutQuoted("No thanks.\n\nBook time with me\nWorking hours: PST (UTC-8)").shown).toBe("No thanks.");
    // a reply that merely mentions working hours in a sentence stays whole
    expect(cutQuoted("Our working hours are 9 to 5, so call after lunch.").cut).toBe(false);
  });

  it("cuts at a rule line made of underscores, dashes, equals signs or asterisks, and never shows one (Sanity 76)", () => {
    const icims = "Please see our pricing.\nExample Pricing Options:\n________________________________________________________________\nFrom: Sam Other <sam.other@beacon.example>\nSent: 12 November 2026 12:51\nTo: Alex Example <alex@sample.example>";
    expect(cutQuoted(icims)).toEqual({ shown: "Please see our pricing.\nExample Pricing Options:", cut: true });
    for (const rule of ["___", "---", "===", "***", "_-_=*_", "________________"]) {
      expect(cutQuoted(`No thanks.\n${rule}\nExample Sender\nDirector of Sales, Sample Group`)).toEqual({ shown: "No thanks.", cut: true });
    }
    // a rule line is never in the preview even when it is the first line
    expect(cutQuoted("________\nNo thanks.").shown).toBe("No thanks.");
    // two characters of dashes, or a dash in a sentence, are ordinary text
    expect(cutQuoted("OK -- see you Tuesday - 10am\n-- \n").shown).toBe("OK -- see you Tuesday - 10am");
    expect(cutQuoted("Fine.\n--").cut).toBe(true);
    expect(cutQuoted("a - b\nc = d").cut).toBe(false);
  });

  it("a rule or decoration line is any line of five or more marks with no letter or digit, however it is padded (Sanity 76b)", () => {
    const NBSP = "\u00A0";
    const ZW = "\u200B";
    const lines = [
      "_".repeat(40), "\u2581".repeat(40), "\u2500".repeat(40), "\u2014".repeat(40), "\u2013".repeat(12), "~".repeat(10), "#".repeat(8), "\u2550".repeat(20),
      `${NBSP}${"_".repeat(30)}${NBSP}${ZW}`, `${ZW}${"\u2581".repeat(30)}${NBSP}${NBSP}`, `${"\u2500".repeat(10)}${ZW}${"\u2500".repeat(10)}`, `${"\u2014".repeat(20)}\r`, "___", "---",
    ];
    for (const rule of lines) {
      expect(isRuleLine(rule)).toBe(true);
      expect(cutQuoted(`Beacon Pricing Options:\n${rule}\nFrom: Sam Other <sam.other@beacon.example>\nSent: 12 November 2026 12:51\nTo: Alex Example <alex@sample.example>`)).toEqual({ shown: "Beacon Pricing Options:", cut: true });
      expect(cutQuoted(`No thanks.\r\n${rule}\r\nExample Sender`).shown).toBe("No thanks.");
      expect(cutQuoted(`${rule}\nNo thanks.`).shown).toBe("No thanks.");
    }
    // not rule lines: letters or digits, too short, or an ordinary dash in a sentence
    for (const text of ["?????", "!!!!!", "?!?!?!", ".....", "\u2022\u2022\u2022\u2022\u2022", "\u2022 \u2022 \u2022 \u2022 \u2022", "\uD83D\uDC4D\uD83D\uDC4D\uD83D\uDC4D\uD83D\uDC4D\uD83D\uDC4D", ";;;;;;", "Q3 ____", "-- ", "a ----- b", "....", "1-2-3-4-5", "\u00E9\u00E9\u00E9\u00E9\u00E9", "\u4E2D\u6587\u4E2D\u6587\u4E2D"]) expect(isRuleLine(text)).toBe(false);
    expect(cutQuoted("OK \u2014 see you Tuesday\nFine").cut).toBe(false);
  });

  it("handles the shape Data measured on the live Teams invitation: CRLF lines, an empty first line, then 80, 32 and 80 underscore rules between text lines (synthetic words)", () => {
    const rule = (n: number) => "_".repeat(n);
    const text = ["", rule(80), "Example Pricing Options:", "A line of ordinary words about the pilot", "Another line of the invitation text", "Short line", rule(32), "Join the invitation using the details below and confirm", rule(80), "", ""].join("\r\n");
    const { shown, cut } = cutQuoted(text);
    expect(cut).toBe(true);
    expect(shown).toContain("Example Pricing Options:");
    expect(shown).not.toMatch(/_{3,}/);
    expect(shown).not.toContain("Join the invitation");
    // a message that is nothing but dividers and one line keeps that line
    expect(cutQuoted(["", rule(80), "Example Pricing Options:", ""].join("\r\n")).shown).toBe("Example Pricing Options:");
    // a reply with a rule line right under its words
    expect(cutQuoted(["No thanks.", rule(80), "Example Sender"].join("\r\n")).shown).toBe("No thanks.");
  });

  it("an exact synthetic copy of the live shape: CRLF line ends, a title line, an empty line, 80 underscores, a 23-character line, text, 80 underscores", () => {
    const rule = "_".repeat(80);
    const crlf = ["Example Pricing Options:", "", rule, "A twenty three chars ln", "Text of the invitation goes here", rule, "More text under the second rule"].join("\r\n");
    expect("A twenty three chars ln".length).toBe(23);
    expect(cutQuoted(crlf)).toEqual({ shown: "Example Pricing Options:", cut: true });
    // the same with a lone CR, and with LF
    expect(cutQuoted(crlf.replace(/\r\n/g, "\r")).shown).toBe("Example Pricing Options:");
    expect(cutQuoted(crlf.replace(/\r\n/g, "\n")).shown).toBe("Example Pricing Options:");
    // a rule right at the start (after an empty line) is removed from the preview, not only used to cut
    const leading = ["", rule, "A twenty three chars ln", "Text of the invitation goes here", rule].join("\r\n");
    const shown = cutQuoted(leading).shown;
    expect(shown).toBe("A twenty three chars ln\nText of the invitation goes here");
    expect(shown).not.toMatch(/[_\r]/);
    // no upper limit on the rule's length
    expect(cutQuoted(`No thanks.\r\n${"_".repeat(5000)}\r\nSender`).shown).toBe("No thanks.");
  });

  it("masks phone numbers, emails, web addresses and street addresses inside a sentence, and nothing that only looks like them (Sanity 79)", () => {
    expect(cutQuoted("Message me on WhatsApp at +44 7425 668029 or call (555) 010-0199 x116 after lunch.").shown).toBe("Message me on WhatsApp at [phone] or call [phone] after lunch.");
    expect(cutQuoted("My national number is 07425 668029, thanks.").shown).toBe("My national number is [phone], thanks.");
    expect(cutQuoted("Write to alex@sample.example or see https://sample.example/pricing and www.sample.example for details.").shown).toBe("Write to [email] or see [link] and [link] for details.");
    expect(cutQuoted("We are at 100 Example Street, Suite 200, Sampletown if you want to drop by.").shown).toBe("We are at [address] if you want to drop by.");
    // dates, prices, percentages, years and small numbers are not phone numbers
    for (const text of ["Let us meet on 12 Nov or 2026-11-12 or 12/11/2026.", "The budget is $500K, maybe $1 200 000 or 88% of that.", "We grew 2024-2026 by 150% to 1,234,567 users.", "Call me at 4pm, room 12, floor 3, seat 4567."])
      expect(cutQuoted(text)).toEqual({ shown: text, cut: false });
  });

  it("keeps a run of question marks, exclamation marks, dots, bullets or emoji a person typed after their words (it is not a rule line)", () => {
    for (const typed of ["?????", "!!!!!", "\uD83D\uDC4D\uD83D\uDC4D\uD83D\uDC4D\uD83D\uDC4D\uD83D\uDC4D", ".....", "\u2022\u2022\u2022\u2022\u2022"]) {
      expect(cutQuoted(`Sounds good\n${typed}\nSee you then`)).toEqual({ shown: `Sounds good\n${typed}\nSee you then`, cut: false });
    }
    // while a drawn divider still cuts
    expect(cutQuoted("Sounds good\n\u2500\u2500\u2500\u2500\u2500\u2500\nSee you then").shown).toBe("Sounds good");
    expect(cutQuoted("Sounds good\n~~~~~~\nSee you then").shown).toBe("Sounds good");
    expect(cutQuoted("Sounds good\n######\nSee you then").shown).toBe("Sounds good");
  });
});
