export interface CommentBody { text: string; quote: string | null; prefix: string; suffix: string; closed: boolean }
const str = (value: unknown) => (typeof value === "string" ? value : "");

/** A comment event's body as the person wrote it. The API stores a comment posted through the comment endpoint as JSON ({"text", "quote", "prefix", "suffix", "closed"}); a plain body (older comments, system lines) comes back as it is. Never shows the JSON. */
export function decodeComment(body: unknown): CommentBody {
  const raw = str(body);
  if (raw.startsWith("{")) {
    try {
      const json = JSON.parse(raw) as Record<string, unknown>;
      if (json && typeof json === "object" && "text" in json) return { text: str(json.text), quote: str(json.quote) || null, prefix: str(json.prefix), suffix: str(json.suffix), closed: json.closed === true };
    } catch { /* a plain comment that happens to start with a brace */ }
  }
  return { text: raw, quote: null, prefix: "", suffix: "", closed: false };
}
