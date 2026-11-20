// Older mail quoted under a reply, then the sender's signature and legal footer: none of it is what they said.
const QUOTED = [
  /^--\s*$/m, /^\s*Sent from my /im, /^\s*Sent from (Mail|Outlook|Yahoo)/im, /^\s*Get Outlook for /im,
  /^\s*(CONFIDENTIALITY|CONFIDENTIAL|DISCLAIMER)\b/m, /^\s*This (e-?mail|message)\b.{0,200}\b(confidential|intended)\b/im,
/^\s*>/m, /^\s*On .{5,200}wrote:\s*$/m, /^\s*-{2,}\s*(Original Message|Forwarded message)/im, /^\s*From:\s.+\n\s*(Sent|Date):/im, /^\s*_{5,}\s*$/m];

/** What was written, without the older mail quoted under it or the signature and disclaimer after it (display only; the stored text is unchanged). */
export function cutQuoted(text: string): { shown: string; cut: boolean } {
  const at = Math.min(...QUOTED.map((pattern) => text.search(pattern)).filter((i) => i > 0), text.length);
  return at < text.length ? { shown: text.slice(0, at).trimEnd(), cut: true } : { shown: text, cut: false };
}

