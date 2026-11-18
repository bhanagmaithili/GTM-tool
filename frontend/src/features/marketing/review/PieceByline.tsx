import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Field, Select } from "@/shared/ui";

const MINUTE = 60_000;

/** Who a founder or leader post is for: the person whose voice it is in, whose byline step approves it, and whose profile "Copy post and open LinkedIn" opens. Founder and leader posts only. Anyone who may edit the piece can change it; everyone else just reads it. Nothing is sent. */
export function PieceByline({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } });
  if (piece.kind !== "founder_post") return null;
  const saved = piece.byline?.id ?? "";
  if (!piece.can_edit) {
    return (
      <section aria-label="Who it is for" className="flex flex-col gap-1 text-sm">
        <h3 className="text-sm font-medium">Who it is for</h3>
        <p className={piece.byline ? undefined : "text-fg-muted"}>{piece.byline?.name ?? "No one named yet."}</p>
      </section>
    );
  }
  const people = team.data ?? [];
  // A byline who has since left the team still shows, so the box never lies about who it is saved as.
  const known = !saved || people.some((person) => person.id === saved);
  return (
    <section aria-label="Who it is for" className="flex flex-col gap-2">
      <Field label="Who it is for">
        <Select aria-label="Who the post is for" disabled={busy} value={saved} onChange={(event) => save({ byline_id: event.target.value || null })}>
          <option value="">Pick the founder or leader</option>
          {!known && piece.byline ? <option value={saved}>{piece.byline.name}</option> : null}
          {people.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </Select>
      </Field>
      <p className="text-sm text-fg-muted">The founder or leader approves the byline step, and the post opens their LinkedIn profile.</p>
    </section>
  );
}
