import { type ReactNode, useRef, useState } from "react";

import { Button } from "@/shared/ui";
import { PlainDraft } from "../review/PlainDraft";
import { type Anchor, plainOf } from "./commentModel";

const CONTEXT = 30;
const HEIGHT = 36;

/** The draft as rendered words (Markdown shown as formatting, never as stars; a JSON draft as its readable Preview, passed as children). Selecting a passage, by dragging or by triple-click, offers "Comment on this" right above the selection. The quote is the selected words (the first block when several are selected), with the text just before and after it taken from the draft's own words, so it can be found again. */
export function DraftView({ text, onAnchor, children }: { text: string; onAnchor?: (anchor: Anchor) => void; children?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [picked, setPicked] = useState<(Anchor & { top: number }) | null>(null);
  const read = () => {
    const selected = window.getSelection();
    const quote = (selected?.toString() ?? "").split(/\n+/).map((line) => line.trim()).find(Boolean)?.slice(0, 300) ?? "";
    const inside = (node: Node | null | undefined) => !!node && !!box.current?.contains(node);
    if (!selected || selected.isCollapsed || !quote || !(inside(selected.anchorNode) || inside(selected.focusNode))) return setPicked(null); // a triple-click can end in the next block: either end inside is enough
    const words = children ? plainOf(text) : (box.current?.textContent ?? "");
    const found = words.indexOf(quote);
    const at = Math.max(found, 0);
    const rect = selected.getRangeAt?.(0)?.getBoundingClientRect?.();
    const top = rect && box.current ? Math.max(0, rect.top - box.current.getBoundingClientRect().top - HEIGHT) : 0; // above the selection, wherever it is in a long article
    setPicked({ quote, prefix: found < 0 ? "" : words.slice(Math.max(0, at - CONTEXT), at), suffix: found < 0 ? "" : words.slice(at + quote.length, at + quote.length + CONTEXT), top });
  };
  return (
    <div ref={box} className="relative" onMouseUp={read} onKeyUp={read}>
      {children ?? <PlainDraft text={text} />}
      {picked && onAnchor ? (
        <div className="absolute left-0 z-10" ref={(el) => { if (el) el.style.top = `${picked.top}px`; }}>
          <Button size="sm" variant="primary" onMouseDown={(event) => event.preventDefault()} onClick={() => { onAnchor({ quote: picked.quote, prefix: picked.prefix, suffix: picked.suffix }); setPicked(null); window.getSelection()?.removeAllRanges(); }}>Comment on this</Button>
        </div>
      ) : null}
    </div>
  );
}
