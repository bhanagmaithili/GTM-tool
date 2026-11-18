import { useState } from "react";
import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, Field, Input } from "@/shared/ui";

// The generated piece type learns `competitor` when the API client is regenerated; until then it is read and sent through these casts.
const competitorOf = (piece: ContentPieceDetail) => (piece as ContentPieceDetail & { competitor?: string | null }).competitor ?? "";
const asChange = (competitor: string) => ({ competitor }) as unknown as ContentPieceChange;

/** The competitor a comparison page compares us with. Comparison pages only; when your admin has turned the rule on, Send for review waits until it is filled in. Read-only unless you may edit the piece. Nothing is sent. */
export function PieceCompetitor({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const saved = competitorOf(piece);
  const [typed, setTyped] = useState<string | null>(null);
  const value = typed ?? saved;
  if (piece.kind !== "comparison_page") return null;
  if (!piece.can_edit) {
    return (
      <section aria-label="Competitor" className="flex flex-col gap-1 text-sm">
        <h3 className="text-sm font-medium">Competitor</h3>
        <p className={saved ? undefined : "text-fg-muted"}>{saved || "No competitor named yet."}</p>
      </section>
    );
  }
  return (
    <section aria-label="Competitor" className="flex flex-col gap-2">
      <Field label="Competitor" hint="Name one company (for example Rocketlane), not a category. The writer needs a real company to compare us with.">
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="Competitor" className="min-w-0 flex-1" value={value} maxLength={120} placeholder="Competitor's name" onChange={(event) => setTyped(event.target.value)} />
          <Button disabled={busy || value.trim() === saved} onClick={() => save(asChange(value.trim()))}>
            Save competitor
          </Button>
        </div>
      </Field>
    </section>
  );
}
