import { useState } from "react";

import { useListPieceFiles, useMarkContentPiecePosted } from "@/shared/api/generated/content/content";
import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, Field, Input, toast } from "@/shared/ui";
import { copyText, imagesAsWords, plainText } from "../toolpublish/copyText";
import { postedPlaceholder } from "../toolpublish/labels";
import { postLinkFor } from "./postLinks";

type How = "link" | "brevo" | "no_link";
interface Props {
  piece: ContentPieceDetail;
  busy: boolean;
  run: (action: () => Promise<unknown>, done: string) => Promise<void>;
}

const today = () => new Date().toISOString().slice(0, 10);
const SAYS: Record<How, string> = {
  link: "Starts the 14-day measure.",
  brevo: "Marked as posted from the send date; the 14-day measure counts from that date. Brevo numbers are not read into the CRM yet.",
  no_link: "Marked as posted, but the 14-day measure does not start: it needs a public link.",
};

/** The Make live box for the person who posts an approved piece by hand: 1 copy the text, 2 open where to post, 3 say where it is now. Nothing is posted from here. */
export function MakeLive({ piece, busy, run }: Props) {
  const mark = useMarkContentPiecePosted();
  const files = useListPieceFiles(piece.id, { query: { staleTime: 10_000 } }).data?.files ?? [];
  const [how, setHow] = useState<How>("link");
  const [url, setUrl] = useState("");
  const [sentOn, setSentOn] = useState(today());
  const where = postLinkFor(piece);
  const newsletter = piece.kind === "newsletter";
  const copy = async (text: string, said: string) => (await copyText(text)) ? toast.success(said) : toast.error("Couldn't copy. Select the text and copy it by hand.");
  const valid = how === "link" ? /^https?:\/\/\S+\.\S+/.test(url.trim()) : how === "brevo" ? !!sentOn && sentOn <= today() : true;
  const body = how === "link" ? { url: url.trim(), how } : how === "brevo" ? { how, sent_on: sentOn } : { how };
  return (
    <section aria-label="Make live" className="flex flex-col gap-3 rounded-lg border border-line p-3">
      <h3 className="text-sm font-medium">Make live</h3>
      <p className="text-sm text-fg-muted">Approved. You post it by hand in three steps. The CRM posts nothing.</p>
      <div className="flex flex-col gap-1.5" aria-label="Step 1: copy the text">
        <p className="text-sm font-medium">1. Copy the text</p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => void copy(plainText(piece.body, files), "Text copied")}>Copy text</Button>
          <Button size="sm" onClick={() => void copy(imagesAsWords(piece.body, files), "Copied as markdown")}>Copy as markdown</Button>
        </div>
      </div>
      <div className="flex flex-col gap-1.5" aria-label="Step 2: open where to post">
        <p className="text-sm font-medium">2. Open where to post</p>
        {where ? (
          <>
            <a className="text-sm text-brand underline" href={where.url} target="_blank" rel="noopener noreferrer">{where.label}</a>
            {where.generic ? <p className="text-xs text-fg-muted">{where.note}</p> : null}
          </>
        ) : (
          <p className="text-sm text-fg-muted">No link for this kind of piece. Post it where it belongs.</p>
        )}
      </div>
      <div className="flex flex-col gap-2" aria-label="Step 3: say where it is now">
        <p className="text-sm font-medium">3. Say where it is now</p>
        <div role="radiogroup" aria-label="Where it is now" className="flex flex-wrap gap-3 text-sm">
          <label className="flex items-center gap-1.5"><input type="radio" name="how" checked={how === "link"} onChange={() => setHow("link")} /> A public link</label>
          {newsletter ? <label className="flex items-center gap-1.5"><input type="radio" name="how" checked={how === "brevo"} onChange={() => setHow("brevo")} /> Sent from Brevo</label> : null}
          <label className="flex items-center gap-1.5"><input type="radio" name="how" checked={how === "no_link"} onChange={() => setHow("no_link")} /> No link</label>
        </div>
        {how === "link" ? (
          <Field label="Where it was posted (required)">
            <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder={postedPlaceholder(piece)} inputMode="url" />
          </Field>
        ) : null}
        {how === "brevo" ? (
          <Field label="The day it was sent">
            <Input type="date" value={sentOn} max={today()} onChange={(event) => setSentOn(event.target.value)} />
          </Field>
        ) : null}
        <p className="text-xs text-fg-muted">{SAYS[how]}</p>
        <div>
          <Button variant="primary" disabled={busy || mark.isPending || !valid} onClick={() => void run(() => mark.mutateAsync({ pieceId: piece.id, data: body }), "Marked as posted")}>
            Mark as posted
          </Button>
        </div>
      </div>
    </section>
  );
}
