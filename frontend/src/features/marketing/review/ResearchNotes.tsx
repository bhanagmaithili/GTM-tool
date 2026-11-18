import { useState } from "react";
import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, Field, Textarea } from "@/shared/ui";

const notesOf = (piece: ContentPieceDetail) => piece.research_notes ?? "";
const asChange = (research_notes: string): ContentPieceChange => ({ research_notes });

const HELP = "Paste public, recent sources about the rival: links and key facts. One block per source, with a blank line between blocks.";
const HELP_ARTICLE = "Paste public, recent sources for this article: links and key facts. One block per source, with a blank line between blocks.";

/** The research an author pastes for an article or a comparison page. The content pipeline's drafter will not write without research, so a run waits here until it is filled in (or, for an article, its backlog idea brought evidence). Read-only unless you may edit the piece. Nothing is sent. */
export function ResearchNotes({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const saved = notesOf(piece);
  const [typed, setTyped] = useState<string | null>(null);
  const value = typed ?? saved;
  if (piece.kind !== "comparison_page" && piece.kind !== "article") return null;
  if (!piece.can_edit) {
    return (
      <section aria-label="Research notes" className="flex flex-col gap-1 text-sm">
        <h3 className="text-sm font-medium">Research notes</h3>
        <p className={saved ? "whitespace-pre-wrap" : "text-fg-muted"}>{saved || "No research notes yet."}</p>
      </section>
    );
  }
  return (
    <section aria-label="Research notes" className="flex flex-col gap-2">
      <Field label="Research notes" hint={piece.kind === "comparison_page" ? HELP : HELP_ARTICLE}>
        <Textarea aria-label="Research notes" rows={6} value={value} maxLength={8000} placeholder="https://… and the key fact it shows" onChange={(event) => setTyped(event.target.value)} />
      </Field>
      <div>
        <Button disabled={busy || value.trim() === saved.trim()} onClick={() => save(asChange(value.trim()))}>
          Save research notes
        </Button>
      </div>
    </section>
  );
}
