import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { PackageAgainButton } from "../sequences/PackageAgainButton";

/** What the agent run behind this piece says in plain words (waiting, Drafting, Packaging, a failed draft, or an approved piece that was not packaged), and for an approved piece with no package and none in flight, Package again (asks first; one paid Studio package run; the approved piece is not changed; nothing is posted or sent). */
export function AgentNote({ piece, note, onSaved }: { piece: ContentPieceDetail; note: string | null; onSaved: () => void }) {
  const actions = (piece as ContentPieceDetail & { run_actions?: { run_id: string; can_package_again?: boolean } | null }).run_actions;
  const again = actions?.can_package_again === true;
  if (!note && !again) return null;
  return (
    <section aria-label="Agent" className="flex flex-col gap-2 rounded-md border border-line-subtle p-3 text-sm">
      {note ? <p className="break-words">{note}</p> : null}
      {again && actions ? (
        <div className="flex flex-wrap items-center gap-2">
          <PackageAgainButton run={{ id: actions.run_id, piece_status: piece.status }} onSaved={onSaved} />
          <span className="text-fg-muted">The piece is approved and has no package. It is ready to post by hand meanwhile.</span>
        </div>
      ) : null}
    </section>
  );
}
