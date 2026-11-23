import { type ReactNode, useRef, useState } from "react";

import { Button } from "@/shared/ui";
import { PlainDraft } from "../review/PlainDraft";
import type { Anchor } from "./commentModel";

const CONTEXT = 30;

/** The draft as rendered words (Markdown shown as formatting, never as stars). Selecting a passage offers "Comment on this", which hands the quote with the text just before and after it (so it can be found again). */
export function DraftView({ text, onAnchor, children }: { text: string; onAnchor?: (anchor: Anchor) => void; children?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [picked, setPicked] = useState<Anchor | null>(null);
  const read = () => {
    const selected = window.getSelection();
    const quote = selected?.toString().trim().slice(0, 300) ?? "";
    if (!selected || selected.isCollapsed || !quote || !box.current?.contains(selected.anchorNode)) return setPicked(null);
    const all = box.current.textContent ?? "";
    const at = Math.max(all.indexOf(quote), 0);
    setPicked({ quote, prefix: all.slice(Math.max(0, at - CONTEXT), at), suffix: all.slice(at + quote.length, at + quote.length + CONTEXT) });
  };
  return (
    <div className="flex flex-col gap-1">
      <div ref={box} onMouseUp={read} onKeyUp={read}>{children ?? <PlainDraft text={text} />}</div>
      {picked && onAnchor ? <div><Button size="sm" onClick={() => { onAnchor(picked); setPicked(null); window.getSelection()?.removeAllRanges(); }}>Comment on this</Button></div> : null}
    </div>
  );
}
