// What a reply says, without what was added around it: the older mail quoted under it, the sender's sign-off and signature, and the legal footer.

// Older mail quoted under a reply, and a footer: none of it is what they said.
const QUOTED = [
  /^\s*>/m, /^\s*On .{5,200}wrote:\s*$/m, /^\s*-{2,}\s*(Original Message|Forwarded message)/im, /^\s*From:\s.+\n\s*(Sent|Date):/im, /^\s*_{5,}\s*$/m,
  /^--\s*$/m, /^\s*Sent from my /im, /^\s*Sent from (Mail|Outlook|Yahoo)/im, /^\s*Get Outlook for /im,
  /^\s*(CONFIDENTIALITY|CONFIDENTIAL|DISCLAIMER)\b/m, /^\s*This (e-?mail|message)\b.{0,200}\b(confidential|intended)\b/im,
];

const SIGN_OFF = /^(Best regards|Kind regards|Warm regards|Regards|Best wishes|Best|Cheers|Sincerely|Thanks|Thank you)[,.!]?$/i;
// A line that is just a person's name: one to four short capitalised words, nothing else (no sentence punctuation).
const NAME = /^[A-Z][A-Za-z'’-]{0,19}\.?(?: [A-Z][A-Za-z'’-]{0,19}\.?){0,3}$/;
const TITLE = /\b(Vice President|President|Director|Manager|Officer|CEO|CFO|COO|CTO|CMO|CRO|Head of|Founder|Partner|Principal|Engineer|Consultant|Analyst|Executive|VP|SVP|EVP|Lead|Associate|Operations|Sales|Marketing|Finance)\b/;
const ORG = /\b(Inc|Ltd|LLC|Corp|Corporation|Limited|Holdings|Group|Company|GmbH|PLC|Co)\b\.?/;
const ADDRESS = /\b\d{1,6}\s+[A-Za-z0-9 .'-]*\b(Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Suite|Ste|Floor|Fl|Plaza|Square)\b/i;
const PHONE = /(\+?\d[\d\s().-]{7,}\d)/;

/** Whether a line is the sender's name: every word of one is a word of the other (case aside, an initial matching a word that starts with it: "P. Lee" is "Pat Lee"). */
function isSender(line: string, sender: string): boolean {
  const words = (value: string) => value.toLowerCase().replace(/[^a-z' -]/g, " ").split(/\s+/).filter(Boolean);
  const a = words(line);
  const b = words(sender);
  const within = (words: string[], of: string[]) => words.every((word) => of.some((other) => other === word || (word.length === 1 && other.startsWith(word))));
  return a.length > 0 && b.length > 0 && (within(a, b) || within(b, a));
}

const trimmed = (text: string) => text.split("\n").map((line) => line.trim());
const isSentence = (line: string) => /[.!?]$/.test(line) && line.split(/\s+/).length > 4;
/** A line a signature is made of: a title, a company, an address, a phone number, an email or a web address. Never a sentence the sender wrote to someone. */
const isSignatureLine = (line: string) => /@|https?:\/\/|www\./i.test(line) || PHONE.test(line) || ADDRESS.test(line) || /\|/.test(line) || (TITLE.test(line) && !isSentence(line)) || (ORG.test(line) && !isSentence(line)) || /\d/.test(line);

/** The block from a candidate to the next quoted block or the end, as lines without blanks. */
function blockAfter(lines: string[], from: number): string[] {
  const rest = lines.slice(from).filter(Boolean);
  const marker = rest.findIndex((line) => QUOTED.some((pattern) => pattern.test(line)));
  return marker < 0 ? rest : rest.slice(0, marker);
}

/**
 * Where the signature starts, or -1. It starts at the first sign-off line (Thanks, Regards, Best, Cheers...) or the first line that is just a person's name after the message text, and
 * runs to the end (or to a quoted block) however long it is, as long as it holds no sentence written to the reader: the sign-off has to be the LAST block, so a "Thanks" in the middle
 * with real sentences under it is part of the message. A name needs more evidence than a sign-off word: nothing but signature lines under it (title, company, address, phone, email), or nothing
 * at all after a blank line.
 */
function signatureAt(text: string, sender: string): number {
  const raw = text.split("\n");
  const lines = trimmed(text);
  let offset = 0;
  const starts: number[] = [];
  raw.forEach((line, i) => (starts[i] = (offset += i === 0 ? 0 : (raw[i - 1]?.length ?? 0) + 1)));
  const firstText = lines.findIndex(Boolean);
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? "";
    if (!line || i <= firstText) continue;
    const block = blockAfter(lines, i + 1);
    if (SIGN_OFF.test(line)) {
      if (!block.some(isSentence)) return starts[i] ?? -1;
    } else if (NAME.test(line) && !(lines[i - 1] ?? "").endsWith(",")) {
      // A name with nothing under it is the sender's own name or it follows a sign-off word; any other short capitalised last line ("Call Me Tomorrow") is part of the message.
      const before = lines.slice(0, i).filter(Boolean).pop() ?? "";
      const alone = block.length === 0 && (lines[i - 1] ?? "") === "" && (SIGN_OFF.test(before) || isSender(line, sender));
      if (alone || (block.length > 0 && block.every(isSignatureLine))) return starts[i] ?? -1;
    }
  }
  return -1;
}

// A line at the end of what is shown that only carries contact details (a street address or a phone number): never shown in a list preview.
const contactOnly = (line: string) => ADDRESS.test(line) || (PHONE.test(line) && line.replace(PHONE, "").trim().length < 15);

/** What was written, without the older mail quoted under it or the sign-off, signature and footer after it (display only; the stored text is unchanged). ``sender`` is the person's name on the row, which tells a closing name from a last line of the message. */
export function cutQuoted(text: string, sender = ""): { shown: string; cut: boolean } {
  const at = Math.min(...[...QUOTED.map((pattern) => text.search(pattern)), signatureAt(text, sender)].filter((i) => i > 0), text.length);
  let shown = at < text.length ? text.slice(0, at).trimEnd() : text;
  let cut = at < text.length;
  // Whatever the cut missed, an address or phone number at the end of the preview goes.
  const lines = shown.split("\n");
  while (lines.length > 1 && contactOnly((lines[lines.length - 1] ?? "").trim())) {
    lines.pop();
    cut = true;
  }
  shown = lines.join("\n").trimEnd();
  return { shown, cut };
}

const CLIP = 600;

/** The shown words, ending in exactly one ellipsis: a clip at the last whole word, and any run of dots or ellipses at the end ("feedback....") becomes one. */
export function ended(words: string, clip = CLIP): string {
  const clipped = words.length > clip ? words.slice(0, clip).replace(/\s+\S*$/, "") : words;
  const tidy = clipped.replace(/(?:\.{3,}|…)+\s*$/, "").trimEnd();
  return clipped.length < words.length || tidy.length < clipped.length ? `${tidy}…` : clipped;
}
