// What a reply says, without what was added around it: the older mail quoted under it, the sender's sign-off and signature, and the legal footer.
//
// The cut is at the FIRST of: a quoted line ">", "On <date> ... wrote:", a From:/Sent:/To: header block, a forwarded-message line, "--", "Sent from", a footer;
// a sign-off word line (Best, Regards, Thanks...) with only a signature block under it; or a line that is just a name with a signature block under it. Display only: the stored text is unchanged.

// Older mail quoted under a reply, and a footer: none of it is what they said.
const QUOTED = [
  /^\s*>/m,
  /^\s*On\b[^\n]{5,}\bwrote:?\s*$/im, // "On <date> at <time> <person> <email> wrote:", however long the line
  /^\s*On\b[^\n]{5,300}\n[^\n]{0,200}\bwrote:?\s*$/im, // the same, broken over two lines
  /^\s*-{2,}\s*(Original Message|Forwarded message)/im,
  /^\s*From:\s.+(?:\n[^\n]*){0,5}?\n\s*(?:Sent|Date|To|Cc|Subject):/im, // a From:/Sent:/To: header block
  /^--\s*$/m, /^\s*Sent from my /im, /^\s*Sent from (Mail|Outlook|Yahoo)/im, /^\s*Get Outlook for /im,
  // A meeting invitation pasted into or sent as the mail, and the footer lines of a calendar or out-of-office signature: not what they said.
  /^\s*Microsoft Teams (meeting|Need help)/im, /^\s*Join (the meeting now|on your computer|Zoom Meeting|with Google Meet)/im, /^\s*Meeting ID:/im,
  /^\s*(Upcoming OOO|Working hours)\b\s*:/im, /^\s*Book (a )?time (to meet )?with me/im,
  /^\s*(CONFIDENTIALITY|CONFIDENTIAL|DISCLAIMER)\b/m, /^\s*This (e-?mail|message)\b.{0,200}\b(confidential|intended)\b/im,
];

const SIGN_OFF_WORD = "(?:Best regards|Kind regards|Warm regards|Regards|Best wishes|Best|Cheers|Sincerely|Thanks|Thank you)";
const SIGN_OFF = new RegExp(`^${SIGN_OFF_WORD}[,.!]?$`, "i");
// A sign-off with the name on the same line ("Best, Alex Example (he/him)").
const SIGN_OFF_NAME = new RegExp(`^${SIGN_OFF_WORD}[,!]?\\s+[A-Z][^\\n]{0,200}$`);

// A line that is just a person's name: one to four short capitalised words (a pronoun note or a credential after it is fine), nothing else.
const NAME = /^[A-Z][A-Za-z'’-]{0,19}\.?(?: [A-Z][A-Za-z'’-]{0,19}\.?){0,3}$/;
const TITLE = /\b(Vice President|President|Director|Manager|Officer|CEO|CFO|COO|CTO|CMO|CRO|Head of|Founder|Partner|Principal|Engineer|Consultant|Analyst|Executive|VP|SVP|EVP|Lead|Associate|Operations|Sales|Marketing|Finance)\b/;
const ORG = /\b(Inc|Ltd|LLC|Corp|Corporation|Limited|Holdings|Group|Company|GmbH|PLC|Co)\b\.?/;
const ADDRESS = /\b\d{1,6}\s+[A-Za-z0-9 .'-]*\b(Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Suite|Ste|Floor|Fl|Plaza|Square)\b/i;
const PHONE = /\+?\d[\d\s().-]{7,}\d/;
const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/;
const EMAIL_GLOBAL = new RegExp(EMAIL.source, "g");
const URL = /https?:\/\/\S+|www\.\S+/i;
const URL_GLOBAL = /https?:\/\/[^\s<>)\]]+|www\.[^\s<>)\]]+/gi;
// What a mail client adds around a link or an image: <https://...>, <mailto:...>, <tel:...>, [cid:...], [https://...png].
const LINK_NOISE = /<(?:https?:|mailto:|tel:)[^>\n]*>|\[(?:cid:|https?:|image)[^\]\n]*\]/gi;
const PROSE = new Set("the a an and or but to of in on at for with from by is are was were be been it its this that these those we you i he she they our your their my his her not no can could will would should have has had do does did as if so than then there here which who what when where how about into over under after before".split(" "));

// Spaces of every kind (NBSP included), zero-width characters, soft hyphens and a carriage return: invisible, so ignored when a line is judged.
const INVISIBLE = /[\s\u00A0\u00AD\u200B-\u200F\u2028\u2029\u202F\u2060\uFEFF]/g;

// The marks a divider is drawn with: underscore, the low line and its block-element relatives, hyphen and every dash, equals, asterisk, tilde, hash, and box drawing. Not "?", "!", dots, bullets or emoji:
// five of those typed by a person after their words are part of what they wrote.
const RULE_MARKS = /^[_=*~#\-\u2010-\u2015\u2212\u2500-\u257F\u2580-\u259F]+$/;

/**
 * A rule or decoration line: nothing on it but divider marks (see RULE_MARKS), five or more of them, ignoring spaces, NBSP, zero-width characters and a carriage return; three or more of the plain
 * ASCII ones (_ = * -) count too. Never a line with a letter or digit in it, and never a run of question marks, exclamation marks, dots, bullets or emoji.
 */
export function isRuleLine(raw: string): boolean {
  const visible = raw.replace(INVISIBLE, "");
  if (/^[_=*-]{3,}$/.test(visible)) return true;
  return [...visible].length >= 5 && RULE_MARKS.test(visible);
}

/** Where the first rule line starts after some real text, or -1: it starts a footer or a quoted block. A rule line before any text (a divider at the top) is only left out of the preview. */
function ruleAt(text: string): number {
  let offset = 0;
  let text_seen = false;
  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? "";
    if (isRuleLine(line)) {
      if (text_seen) return offset;
    } else if (line.replace(INVISIBLE, "")) text_seen = true;
    offset += line.length + 1;
  }
  return -1;
}

const withoutLinks = (line: string) => line.replace(LINK_NOISE, " ").replace(/\s+/g, " ").trim();
const hasContact = (line: string) => EMAIL.test(line) || URL.test(line) || PHONE.test(line) || ADDRESS.test(line);

/**
 * A sentence written to the reader: more than six words, with at least three of the small words prose is made of. Punctuation alone proves nothing (a signature line can end in ">" or ")" or "x116",
 * a title or an address in a "." or a "|"), and a line of contact details or a title is never one.
 */
function isSentence(raw: string): boolean {
  const line = withoutLinks(raw);
  if (!line || hasContact(line)) return false;
  const words = line.split(/\s+/);
  if (words.length <= 6) return false;
  if (TITLE.test(line) && !/[.!?]$/.test(line)) return false;
  return words.filter((word) => PROSE.has(word.toLowerCase().replace(/[^a-z]/g, ""))).length >= 3;
}

const isNameLine = (raw: string) => NAME.test(withoutLinks(raw).replace(/\s*\([^)]*\)\s*$/, "").replace(/,\s*[A-Z][A-Za-z.]{1,6}$/, ""));
/** A line a signature is made of: contact details, a title, a company, an image or a link line, or a few capitalised words (a department, a company name). Never a sentence the sender wrote. */
function isSignatureLine(raw: string): boolean {
  const line = withoutLinks(raw);
  if (!line) return true; // a line that was only a link or an image
  if (isSentence(raw)) return false;
  return hasContact(line) || /\|/.test(line) || TITLE.test(line) || ORG.test(line) || /\d/.test(line) || isNameLine(raw) || (line.split(/\s+/).length <= 5 && /^[A-Z]/.test(line) && !/[.!?]$/.test(line));
}

/** Whether a line is the sender's name: every word of one is a word of the other (case aside, an initial matching a word that starts with it: "P. Lee" is "Pat Lee"). */
function isSender(line: string, sender: string): boolean {
  const words = (value: string) => value.toLowerCase().replace(/[^a-z' -]/g, " ").split(/\s+/).filter(Boolean);
  const a = words(line);
  const b = words(sender);
  const within = (list: string[], of: string[]) => list.every((word) => of.some((other) => other === word || (word.length === 1 && other.startsWith(word))));
  return a.length > 0 && b.length > 0 && (within(a, b) || within(b, a));
}

const trimmed = (text: string) => text.split("\n").map((line) => line.trim());

/** The block from a candidate to the next quoted block or the end, as lines without blanks. */
function blockAfter(lines: string[], from: number): string[] {
  const rest = lines.slice(from).join("\n");
  const marker = Math.min(...QUOTED.map((pattern) => rest.search(pattern)).filter((i) => i >= 0), rest.length);
  return rest.slice(0, marker).split("\n").filter(Boolean);
}

/**
 * Where the signature starts, or -1: the first sign-off word line (Thanks, Regards, Best, Cheers...), alone or with the name after it, or the first line that is just a name, after the message
 * text; everything after it is the signature however long, as long as it holds no sentence written to the reader. The sign-off has to be the LAST block, so a "Thanks" in the middle with real
 * sentences under it is part of the message. A name needs more evidence than a sign-off word: only signature lines under it, or nothing at all when it is the sender's own name or follows a sign-off.
 */
function signatureAt(text: string, sender: string): number {
  const raw = text.split("\n");
  const lines = trimmed(text);
  const starts: number[] = [];
  let offset = 0;
  raw.forEach((line, i) => {
    starts[i] = offset;
    offset += line.length + 1;
    void line;
  });
  const firstText = lines.findIndex(Boolean);
  for (let i = firstText + 1; i < lines.length; i += 1) {
    const line = lines[i] ?? "";
    if (!line) continue;
    const block = blockAfter(lines, i + 1);
    if (SIGN_OFF.test(line) || (SIGN_OFF_NAME.test(line) && !isSentence(line) && line.split(/\s+/).length <= 14)) {
      if (!block.some(isSentence)) return starts[i] ?? -1;
    } else if (isNameLine(line) && !(lines[i - 1] ?? "").endsWith(",")) {
      const before = lines.slice(0, i).filter(Boolean).pop() ?? "";
      const alone = block.length === 0 && (lines[i - 1] ?? "") === "" && (SIGN_OFF.test(before) || isSender(line, sender));
      if (alone || (block.length > 0 && block.every(isSignatureLine))) return starts[i] ?? -1;
    }
  }
  return -1;
}

// A line at the end of what is shown that only carries contact details (a street address or a phone number): never shown in a list preview.
const contactOnly = (line: string) => ADDRESS.test(line) || (PHONE.test(line) && line.replace(PHONE, "").trim().length < 15);
// A line that is nothing but a phone number, an email, a web address, an image or a link, with at most a letter or two ("P", "t:", "Tel") before it.
// Lines an invitation is made of, wherever they turn up: never shown ("Meeting ID: 111 222", "Passcode: Ab1", "Dial in by phone", "+1 555 0100,,123456789# United States", "Phone conference ID: 123 456 789#").
const MEETING_LINE = /^\s*(Meeting ID|Passcode|Password|Dial in by phone|Phone conference ID|Need help\?|Or call in|One tap mobile|Join (the meeting|on your computer|Zoom Meeting|with Google Meet)|Click here to join|Microsoft Teams meeting)\b|^\s*\+?\d[\d ,()-]{5,}#/i;

function isContactLine(raw: string): boolean {
  if (MEETING_LINE.test(raw) || isRuleLine(raw)) return true;
  const left = withoutLinks(raw).replace(EMAIL, " ").replace(URL, " ").replace(PHONE, " ").replace(/x\d+/gi, " ").replace(/[|:;,()\-–]/g, " ").trim();
  const had = EMAIL.test(raw) || URL.test(raw) || PHONE.test(raw) || LINK_NOISE.test(raw);
  LINK_NOISE.lastIndex = 0;
  return had && left.split(/\s+/).filter(Boolean).length <= 1 && left.length <= 6;
}

/** What was written, without the older mail quoted under it or the sign-off, signature and footer after it (display only; the stored text is unchanged). ``sender`` is the person's name on the row, which tells a closing name from a last line of the message. Phone, email, web address and image lines, and the link noise around a name, are never shown. */
export function cutQuoted(original: string, sender = ""): { shown: string; cut: boolean } {
  // Line ends first: CRLF and a lone CR become LF before any line is looked at, so no line carries a trailing "\r" and a rule line is one whole line whatever its length.
  const text = original.replace(/\r\n?/g, "\n");
  // FIRST the first quote marker ("On ... wrote:", a From:/Sent:/To: block, a ">" line, "Sent from", "--", a footer): nothing from there on is visible text, so a quote header can never be
  // mistaken for a sentence in a signature block above it. THEN the sign-off or name cut on what is above it.
  const marker = Math.min(...[...QUOTED.map((pattern) => text.search(pattern)), ruleAt(text)].filter((i) => i > 0), text.length);
  const above = marker < text.length ? text.slice(0, marker).trimEnd() : text;
  const signature = signatureAt(above, sender);
  const at = signature > 0 ? Math.min(signature, above.length) : above.length;
  let cut = marker < text.length || at < above.length;
  let lines = above.slice(0, at).trimEnd().split("\n");
  // Whatever the cut missed: an address or a phone number at the end, and any line that is only contact details or an image, go; the noise around a link goes from the rest.
  while (lines.length > 1 && contactOnly((lines[lines.length - 1] ?? "").trim())) {
    lines.pop();
    cut = true;
  }
  const kept = lines.filter((line) => !isContactLine(line));
  if (kept.length !== lines.length && kept.length > 0) cut = true;
  lines = kept.length > 0 ? kept : lines;
  const shown = lines.map((line) => line.replace(LINK_NOISE, "").replace(/[ \t]+$/g, "")).join("\n").replace(/^(?:[ \t]*\r?\n)+/, "").trimEnd();
  if (shown !== text.trimEnd() && !cut) cut = true;
  const masked = maskInline(shown);
  return { shown: masked, cut: cut || masked !== shown };
}

// What is masked in the preview, inside a sentence too: a phone number (international or national, 7 to 15 digits with spaces, dashes, dots, parentheses or an extension), an email address, a web
// address, a street address. A date ("12 Nov", "2026-11-12", "12/11/2026"), a price ("$500K", "$1 200 000"), a percentage ("88%") and a year range ("2024-2026") are not phone numbers.
const PHONE_INLINE = /(?<![\w$€£%.,/-])\+?\(?\d[\d\s().-]{5,}\d(?:\s?(?:x|ext\.?)\s?\d{1,5})?(?![\w%])/gi;
const ADDRESS_INLINE = /\b\d{1,6}\s+[A-Za-z0-9 .'-]{2,40}?\b(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Suite|Ste|Floor|Fl|Plaza|Square)\b\.?(?:,\s*(?:(?:Suite|Ste|Floor|Fl|Unit|Apt|Room)\s*#?\w+|[A-Z]{2}\s*\d{4,6}(?:-\d{4})?|\d{4,6}(?:-\d{4})?|[A-Z][A-Za-z.'-]*(?: [A-Z][A-Za-z.'-]*)?)){0,4}/g;
const NOT_A_PHONE = [/^\d{4}-\d{2}-\d{2}$/, /^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$/, /^\d{4}\s?-\s?\d{4}$/];

/** The preview's text with phone numbers, email addresses, web addresses and street addresses replaced by [phone], [email], [link] and [address]. The whole message is still available unmasked. */
export function maskInline(text: string): string {
  return text
    .replace(URL_GLOBAL, "[link]")
    .replace(EMAIL_GLOBAL, "[email]")
    .replace(ADDRESS_INLINE, "[address]")
    .replace(PHONE_INLINE, (found) => {
      const digits = found.replace(/\D/g, "").length;
      return digits < 7 || digits > 15 || NOT_A_PHONE.some((pattern) => pattern.test(found.trim())) ? found : found.endsWith(" ") ? "[phone] " : "[phone]";
    });
}

const CLIP = 600;

/** The shown words, ending in exactly one ellipsis: a clip at the last whole word, and any run of dots or ellipses at the end ("feedback....") becomes one. */
export function ended(words: string, clip = CLIP): string {
  const clipped = words.length > clip ? words.slice(0, clip).replace(/\s+\S*$/, "") : words;
  const tidy = clipped.replace(/(?:\.{3,}|…)+\s*$/, "").trimEnd();
  return clipped.length < words.length || tidy.length < clipped.length ? `${tidy}…` : clipped;
}
