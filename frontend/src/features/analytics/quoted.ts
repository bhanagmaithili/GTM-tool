// Older mail quoted under a reply, then the sender's sign-off, signature and legal footer: none of it is what they said.
const QUOTED = [
  /^\s*>/m, /^\s*On .{5,200}wrote:\s*$/m, /^\s*-{2,}\s*(Original Message|Forwarded message)/im, /^\s*From:\s.+\n\s*(Sent|Date):/im, /^\s*_{5,}\s*$/m,
  /^--\s*$/m, /^\s*Sent from my /im, /^\s*Sent from (Mail|Outlook|Yahoo)/im, /^\s*Get Outlook for /im,
  /^\s*(CONFIDENTIALITY|CONFIDENTIAL|DISCLAIMER)\b/m, /^\s*This (e-?mail|message)\b.{0,200}\b(confidential|intended)\b/im,
];

const SIGN_OFF = /^[ \t]*(Best regards|Kind regards|Warm regards|Regards|Best wishes|Best|Cheers|Sincerely|Thanks|Thank you)[,.!]?[ \t]*$/gim;

/** What follows a sign-off is a signature block when it is a few short lines with no sentence in them (name, title, company, phone), or nothing, or the start of quoted mail or a footer. */
function isSignature(rest: string): boolean {
  const lines = rest.split("\n").map((line) => line.trim()).filter(Boolean);
  if (lines.length === 0) return true;
  if (QUOTED.some((pattern) => lines[0] !== undefined && pattern.test(lines[0]))) return true;
  return lines.length <= 6 && lines.every((line) => line.length <= 70 && !(/[.!?]$/.test(line) && line.split(/\s+/).length > 4));
}

/** The first sign-off that really closes the message: "Thanks" in the middle, with more sentences under it, is part of what they wrote. */
function signOffAt(text: string): number {
  for (const match of text.matchAll(SIGN_OFF)) {
    const at = match.index ?? 0;
    if (at > 0 && isSignature(text.slice(at + match[0].length))) return at;
  }
  return -1;
}

/** What was written, without the older mail quoted under it or the sign-off, signature and disclaimer after it (display only; the stored text is unchanged). */
export function cutQuoted(text: string): { shown: string; cut: boolean } {
  const at = Math.min(...[...QUOTED.map((pattern) => text.search(pattern)), signOffAt(text)].filter((i) => i > 0), text.length);
  return at < text.length ? { shown: text.slice(0, at).trimEnd(), cut: true } : { shown: text, cut: false };
}
