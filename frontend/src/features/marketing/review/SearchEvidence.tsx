import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Checkbox } from "@/shared/ui";

/** Whether what Search Console, the website checks and the AI answers audit say about the page is added to this piece's research. On unless its author turns it off. Read only unless you may edit the piece; nothing is sent. */
export function SearchEvidence({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  if (piece.kind !== "article" && piece.kind !== "comparison_page" && piece.kind !== "page") return null;
  const on = piece.use_search_evidence !== false;
  if (!piece.can_edit) return <p className="text-sm text-fg-muted">{on ? "Search evidence is added to this piece's research." : "Search evidence is turned off for this piece."}</p>;
  return (
    <section aria-label="Search evidence" className="flex flex-col gap-1">
      <Checkbox checked={on} label="Add search evidence to the research" onChange={(next) => (busy ? undefined : save({ use_search_evidence: next }))} />
      <p className="text-xs text-fg-muted">The page's Search Console numbers, its open website checks and AI answers that do not name Beacon on this topic. Your own research notes are never replaced.</p>
    </section>
  );
}
