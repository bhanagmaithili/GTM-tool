import { useState } from "react";

import { useGetContentPieceToolPublish, useMarkContentPiecePosted } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { utc } from "./utcTime";
import { Button, Field, Input } from "@/shared/ui";
import { PublishPanel } from "./PublishPanel";
import { postedPlaceholder } from "../toolpublish/labels";

interface Props {
  piece: ContentPieceDetail;
  busy: boolean;
  run: (action: () => Promise<unknown>, done: string) => Promise<void>;
}

/** After an approved piece is posted by hand: say where (the address is required and is kept on its asset). Once posted, show where. A piece with a website section is marked posted by the website check instead (see PublishPanel). */
export function PostPanel({ piece, busy, run }: Props) {
  const mark = useMarkContentPiecePosted();
  const [url, setUrl] = useState("");
  // The server refuses Mark as posted by hand while the tool reports on this piece (by_tool_only): do not offer the box then. Asked only for an approved piece; the card on the piece reads the same answer.
  const toolView = useGetContentPieceToolPublish(piece.id, { query: { enabled: piece.status === "approved" } });
  if (piece.status === "posted") {
    return (
      <p className="text-sm text-fg-muted">
        Posted{piece.posted_at ? ` ${formatDateTime(utc(piece.posted_at))}` : ""}:{" "}
        {piece.posted_url ? (
          <a className="break-all text-brand underline" href={piece.posted_url} target="_blank" rel="noreferrer">
            {piece.posted_url}
          </a>
        ) : null}
      </p>
    );
  }
  if (piece.status !== "approved") return null;
  if (piece.publish?.by_check_only) return <PublishPanel piece={piece} busy={busy} run={run} />; // goes to the website: marked posted by the website check, never by hand
  if (toolView.data?.by_tool_only) return <p className="text-sm text-fg-muted">Approved. This one goes out through its tool, which reports back when it is posted or sent. Use the button on the piece, or Refresh status.</p>; // the server's own words (posting.py mark-posted)
  if (piece.kind === "page") return <p className="text-sm text-fg-muted">Approved. A page is never marked as posted by hand: it goes to the website staging area, a team member takes it live, and the CRM marks it posted when it sees it live.</p>; // the server refuses it for every page (posting.py mark-posted)
  if (!piece.can_post) return <p className="text-sm text-fg-muted">Approved. {piece.author?.name ?? "Its author"} posts it by hand and marks it as posted; the CRM posts nothing.</p>;
  const valid = /^https?:\/\/\S+\.\S+/.test(url.trim());
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <p className="text-sm text-fg-muted">Approved. Post it by hand, then say where. The CRM posts nothing.</p>
      <Field label="Where it was posted (required)">
        <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder={postedPlaceholder(piece)} inputMode="url" />
      </Field>
      <div>
        <Button variant="primary" disabled={busy || !valid} onClick={() => void run(() => mark.mutateAsync({ pieceId: piece.id, data: { url: url.trim() } }), "Marked as posted")}>
          Mark as posted
        </Button>
      </div>
    </div>
  );
}
