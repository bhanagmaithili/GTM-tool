import { useState } from "react";

import { Button, Tag, Textarea } from "@/shared/ui";
import { stamp } from "../review/utcTime";
import type { Anchor, PieceComment } from "./commentModel";

/** Comments on this piece, newest first, each with the passage it quotes and a Resolve button; the composer stays at the bottom of the panel (sticky). A quote that is no longer in the draft says "text changed". Below lg the panel sits under the draft. */
export function CommentsPanel({ comments, body, anchor, onClearAnchor, canComment, busy, onSend, onResolve }: { comments: PieceComment[]; body: string; anchor: Anchor | null; onClearAnchor: () => void; canComment: boolean; busy: boolean; onSend: (text: string) => Promise<boolean>; onResolve: (id: string) => void }) {
  const [text, setText] = useState("");
  const send = async () => { if (await onSend(text)) setText(""); };
  return (
    <section aria-label="Comments" className="mt-3 flex max-h-[70vh] flex-col rounded-md border border-line">
      <h3 className="px-3 pt-2 text-sm font-semibold">Comments{comments.length ? ` (${comments.filter((c) => !c.resolved).length} open)` : ""}</h3>
      <ul className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-3 text-sm">
        {comments.length === 0 ? <li className="text-fg-muted">No comments yet. Select text in the draft and press Comment on this.</li> : null}
        {comments.map((c) => (
          <li key={c.id} className={c.resolved ? "opacity-60" : undefined}>
            <span className="font-medium">{c.by}</span> <span className="text-fg-muted">{stamp(c.at)}</span> {c.resolved ? <Tag color="green">Resolved</Tag> : null}
            {c.quote ? <blockquote className="my-1 break-words border-l-2 border-line pl-2 text-fg-muted">{c.quote}{body.includes(c.quote) ? null : <Tag color="amber" className="ml-1">text changed</Tag>}</blockquote> : null}
            <p className="whitespace-pre-wrap break-words">{c.text}</p>
            {!c.resolved && canComment ? <Button size="sm" variant="ghost" disabled={busy} onClick={() => onResolve(c.id)}>Resolve</Button> : null}
          </li>
        ))}
      </ul>
      {canComment ? (
        <div className="sticky bottom-0 flex flex-col gap-1 rounded-b-md border-t border-line bg-surface p-2">
          {anchor ? <p className="break-words text-xs text-fg-muted">On: “{anchor.quote}” <button type="button" className="underline" onClick={onClearAnchor}>Clear</button></p> : null}
          <Textarea aria-label="Add a comment" rows={2} value={text} onChange={(e) => setText(e.target.value)} />
          <div><Button variant="primary" disabled={busy || !text.trim()} onClick={() => void send()}>Comment</Button></div>
        </div>
      ) : null}
    </section>
  );
}
