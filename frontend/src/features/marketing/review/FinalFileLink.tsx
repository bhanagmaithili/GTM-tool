import { useState } from "react";
import type { ContentPieceChange, ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, Field, Input } from "@/shared/ui";
import { webLink } from "./StageNote";

const secure = (value: string) => /^https:\/\/\S+$/i.test(value.trim());

/** Where the final video file lives. A video's second approval stage looks at that file, and the link could only be set when the piece was made. Shown for video pieces in stage 2; only someone who may edit the piece can change it. Nothing is sent or uploaded. */
export function FinalFileLink({ piece, busy, save }: { piece: ContentPieceDetail; busy: boolean; save: (data: ContentPieceChange) => void }) {
  const saved = piece.link ?? "";
  const [typed, setTyped] = useState<string | null>(null);
  const value = typed ?? saved;
  if (piece.kind !== "video" || (piece.stage ?? 1) < 2) return null;
  if (!piece.can_edit) {
    const file = webLink(piece.link);
    return (
      <section aria-label="Final file link" className="flex flex-col gap-1 text-sm">
        <h3 className="text-sm font-medium">Final file link</h3>
        {file ? (
          <a className="break-all text-brand underline" href={file} target="_blank" rel="noopener noreferrer">
            {file}
          </a>
        ) : (
          <p className="text-fg-muted">No final file link yet.</p>
        )}
      </section>
    );
  }
  const typedNow = value.trim();
  const bad = typedNow !== "" && !secure(typedNow);
  return (
    <section aria-label="Final file link" className="flex flex-col gap-2">
      <Field label="Final file link" hint="Where the finished video file is, as a web address starting with https://. Then send it for review again.">
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="Final file link" className="min-w-0 flex-1" value={value} maxLength={2000} placeholder="https://" onChange={(event) => setTyped(event.target.value)} />
          <Button disabled={busy || bad || typedNow === saved.trim()} onClick={() => save({ link: typedNow || null } as ContentPieceChange)}>
            Save link
          </Button>
        </div>
      </Field>
      {bad ? (
        <p role="alert" className="text-sm text-danger">
          The link has to be a web address that starts with https://.
        </p>
      ) : null}
    </section>
  );
}
