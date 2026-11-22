import { useState } from "react";

import { Button, Field, Input } from "@/shared/ui";
import type { ContentPieceDetail } from "@/shared/api/generated/model";

import type { FlowStep } from "./piecePageApi";
import { NO_ASSET } from "./steps";

const WEB = /^https?:\/\/\S+$/i;

export function AssetLink({ piece, step, busy, save }: { piece: ContentPieceDetail; step: FlowStep; busy: boolean; save: (link: string | null) => void }) {
  const [text, setText] = useState(piece.link ?? "");
  const value = text.trim();
  const bad = value !== "" && !WEB.test(value);
  return (
    <section aria-label="Asset" className="flex min-w-0 flex-col gap-2 rounded-md border border-line-subtle bg-surface p-3">
      <h2 className="text-sm font-medium text-fg">{step.label}{step.person ? ` (${step.person})` : ""}</h2>
      {piece.link ? (
        <p className="min-w-0 break-all text-sm"><a className="text-accent underline" href={piece.link} target="_blank" rel="noopener noreferrer">Open the asset</a> <span className="text-fg-muted">{piece.link}</span></p>
      ) : (
        <p className="text-sm text-fg-muted">{NO_ASSET}</p>
      )}
      {piece.can_edit ? (
        <div className="flex flex-wrap items-end gap-2">
          <Field className="min-w-0 flex-1" label="Link to the asset" hint="Drive, Figma, YouTube (unlisted) or any web address. Nothing is uploaded here." error={bad ? "The link must start with http:// or https://" : undefined}>
            <Input value={text} placeholder="https://…" onChange={(event) => setText(event.target.value)} />
          </Field>
          <Button disabled={busy || bad || value === (piece.link ?? "")} onClick={() => save(value || null)}>Save link</Button>
        </div>
      ) : null}
    </section>
  );
}
