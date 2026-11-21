import { useState } from "react";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Field, Input, Select } from "@/shared/ui";
import { PieceAttachments } from "./PieceAttachments";
import { onNewFlow } from "./newFlowFlag";

const MINUTE = 60_000;

/** The piece's own call to action, byline and editor, and what its channel still needs before it can go for review. New flow only: on any other channel this renders nothing and the old drawer is unchanged. Nothing here sends or posts. */
export function PieceFields({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * MINUTE, enabled: onNewFlow(piece) } });
  const [words, setWords] = useState(piece.cta_text ?? "");
  const [route, setRoute] = useState(piece.cta_route ?? "");
  if (!onNewFlow(piece)) return null;
  const edit = piece.can_edit;
  const people = team.data ?? [];
  const saved = piece.byline?.id ?? "";
  const missing = piece.required_missing ?? [];
  return (
    <section aria-label="Piece fields" className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Piece fields</h3>
      {missing.length > 0 ? (
        <div role="status" aria-label="Still needed before review" className="rounded-md border p-2 text-sm">
          <p className="font-medium">Still needed before it can go for review</p>
          <ul className="list-disc pl-5">
            {missing.map((item) => (
              <li key={item.field}>{item.reason}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <Field label="Call to action words">
        <Input aria-label="Call to action words" disabled={!edit || busy} value={words} maxLength={200} onChange={(event) => setWords(event.target.value)} onBlur={() => words !== (piece.cta_text ?? "") && save({ cta_text: words.trim() || null })} />
      </Field>
      <Field label="Call to action link">
        <Input aria-label="Call to action link" disabled={!edit || busy} value={route} maxLength={500} placeholder="https://…, /path or a route name like demo_request" onChange={(event) => setRoute(event.target.value)} onBlur={() => route !== (piece.cta_route ?? "") && save({ cta_route: route.trim() || null })} />
      </Field>
      {piece.kind !== "founder_post" ? (
        <Field label="Byline">
          <Select aria-label="Byline" disabled={!edit || busy} value={saved} onChange={(event) => save({ byline_id: event.target.value || null })}>
            <option value="">The author</option>
            {saved && !people.some((person) => person.id === saved) && piece.byline ? <option value={saved}>{piece.byline.name}</option> : null}
            {people.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      <Field label="Editor">
        <Select aria-label="Editor" disabled={!edit || busy} value={piece.editor ?? ""} onChange={(event) => save({ editor: (event.target.value || null) as ContentPieceChange["editor"] })}>
          <option value="">The channel's setting</option>
          <option value="rich">Rich text</option>
          <option value="plain">Plain text</option>
        </Select>
      </Field>
      <PieceAttachments piece={piece} />
      <p className="text-sm text-fg-muted">The call to action and byline go to the website draft. Nothing here sends or posts.</p>
    </section>
  );
}
