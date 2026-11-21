import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Field, Select } from "@/shared/ui";

const MINUTE = 60_000;

/** For a piece whose approval goes to the person it is written for (a founder or leader post): who that is, from the CRM's people. Saved on the piece through the same change the old drawer uses (byline_id). A link only: nothing is sent to them. */
export function PersonPicker({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE } });
  const saved = piece.byline?.id ?? "";
  const people = team.data ?? [];
  const known = !saved || people.some((person) => person.id === saved); // a byline who has left the team still shows, so the box never lies
  return (
    <section aria-label="Who it is for" className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
      <p className="text-sm font-medium">Who it is for</p>
      <p className="text-sm text-fg-muted">This piece goes to the person it is written for to approve, so pick them. It is a link only: nothing is sent to them from here.</p>
      <Field label="Person">
        <Select aria-label="Who the post is for" disabled={busy} value={saved} onChange={(event) => save({ byline_id: event.target.value || null })}>
          <option value="">Pick the founder or leader</option>
          {!known && piece.byline ? <option value={saved}>{piece.byline.name}</option> : null}
          {people.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
        </Select>
      </Field>
    </section>
  );
}
