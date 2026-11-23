import { useMutation } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** A comment on a piece, read from its History events. The backend (hand D) adds the quote/prefix/suffix of a selected passage and a resolve event; until the generated client has those fields they are read through casts here, in ONE place, so renaming them is a one-line change. */
export interface PieceComment { id: string; by: string; at: string; text: string; quote: string | null; prefix: string; suffix: string; resolved: boolean }
export interface Anchor { quote: string; prefix: string; suffix: string }
type Raw = { id: string; kind: string; body?: unknown; by_label?: string; created_at: string } & Record<string, unknown>;
const str = (value: unknown) => (typeof value === "string" ? value : "");

/** Newest first. A comment is resolved when a comment_resolved event names it (by comment_id, ref, or the id as its body). */
export function commentsOf(events: unknown[]): PieceComment[] {
  const all = events as Raw[];
  const resolved = new Set(all.filter((e) => e.kind === "comment_resolved").map((e) => str(e.comment_id) || str(e.ref) || str(e.body)));
  const closed = (e: Raw) => { try { return (JSON.parse(str(e.body)) as { closed?: boolean }).closed === true; } catch { return false; } }; // the note kept with an approval
  return all.filter((e) => e.kind === "comment" && !!e.by && !closed(e)).map((e) => { // only a PERSON's comment: a system line ("The agent couldn't draft this period...") and a kept note stay in History
    let text = str(e.body), quote = str(e.quote), prefix = str(e.prefix), suffix = str(e.suffix);
    if (!quote && text.startsWith("{")) {
      try {
        const json = JSON.parse(text) as Record<string, unknown>;
        text = str(json.text) || str(json.body) || text;
        [quote, prefix, suffix] = [str(json.quote), str(json.prefix), str(json.suffix)];
      } catch { /* a plain comment that happens to start with a brace */ }
    }
    return { id: e.id, by: e.by_label || "Someone", at: e.created_at, text, quote: quote || null, prefix, suffix, resolved: resolved.has(e.id) || e.resolved === true };
  }).reverse();
}

export const openCount = (comments: PieceComment[]) => comments.filter((c) => !c.resolved).length;
/** The comment request: the text, plus the selected passage when there is one. */
export const commentData = (text: string, anchor: Anchor | null) => ({ body: text.trim(), ...(anchor ?? {}) }) as { body: string };
export const useResolveComment = (pieceId: string) => useMutation({ mutationFn: (commentId: string) => apiFetch(`/api/v2/content-pieces/${pieceId}/comments/${commentId}/resolve`, { method: "POST" }) });

/** The words of a draft with no JSON around them: every text value of a JSON draft, one per line (what a reader selects and quotes); a plain draft is returned as it is. */
export function plainOf(body: string): string {
  try {
    const out: string[] = [];
    const walk = (value: unknown) => (typeof value === "string" ? out.push(value) : Array.isArray(value) ? value.forEach(walk) : value && typeof value === "object" ? Object.values(value).forEach(walk) : undefined);
    walk(JSON.parse(body));
    return out.length ? out.join("\n") : body;
  } catch {
    return body;
  }
}
