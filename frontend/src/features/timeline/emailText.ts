// Where an email's own words end and the quoted history it carries begins (spec 53.3).
const REPLY_HEADER = /^on\b.+\bwrote:\s*$/i;
const REPLY_HEADER_START = /^on\b.+/i;
const FORWARD_OR_ORIGINAL = /^-{2,}\s*(original message|forwarded message)\s*-{2,}/i;
const OUTLOOK_FROM = /^\*?from:\*?\s+\S/i;
const OUTLOOK_FOLLOW = /^\*?(sent|date|to|subject):\*?\s/i;
const RULE = /^_{10,}\s*$/;

export interface EmailParts {
  text: string;
  quoted: string;
}

function quoteStarts(lines: string[], index: number): boolean {
  const line = lines[index].trim();
  if (REPLY_HEADER.test(line) || FORWARD_OR_ORIGINAL.test(line) || RULE.test(line)) return true;
  // "On Mon, 3 Nov 2026 at 10:02, Ada <ada@x.com>" with "wrote:" on the next line.
  if (REPLY_HEADER_START.test(line) && /^.*wrote:\s*$/i.test(lines[index + 1]?.trim() ?? "") && line.length < 200) return true;
  if (OUTLOOK_FROM.test(line)) return lines.slice(index + 1, index + 4).some((next) => OUTLOOK_FOLLOW.test(next.trim()));
  return line.startsWith(">");
}

/** The email split at its first quoted reply or forward. All of it is text when nothing above the quote is the sender's own. */
export function splitQuoted(body: string): EmailParts {
  const lines = body.replace(/\r\n/g, "\n").split("\n");
  const at = lines.findIndex((_, index) => quoteStarts(lines, index));
  if (at <= 0) return { text: body.trim(), quoted: "" };
  const text = lines.slice(0, at).join("\n").trim();
  return text ? { text, quoted: lines.slice(at).join("\n").trim() } : { text: body.trim(), quoted: "" };
}
