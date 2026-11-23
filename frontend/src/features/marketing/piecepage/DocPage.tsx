import { type ReactNode, useLayoutEffect, useRef, useState } from "react";

import { Button, Tag, Textarea } from "@/shared/ui";
import { stamp } from "../review/utcTime";
import { type Anchor, type PieceComment } from "./commentModel";
import { markQuotes, textOf } from "./markQuotes";

const CONTEXT = 30;
const GAP = 8;
type Pending = { anchor: Anchor; top: number };

/** The draft on a white page (like a document) with the comment margin on its right. Every OPEN comment's quote is highlighted in the draft and has a card in the margin level with it (stacked when they overlap; under the page on a phone). Selecting words shows a bubble; its composer opens in the margin beside the selection. A comment whose words are gone shows "text changed" below. Resolved comments are behind "All comments". */
export function DocPage({ comments, canComment, editing, busy, onSend, onResolve, children }: { comments: PieceComment[]; canComment: boolean; editing: boolean; busy: boolean; onSend: (text: string, anchor: Anchor | null) => Promise<boolean>; onResolve: (id: string) => void; children: ReactNode }) {
  const page = useRef<HTMLDivElement>(null);
  const cards = useRef<Record<string, HTMLElement | null>>({});
  const [active, setActive] = useState<string | null>(null);
  const [tops, setTops] = useState<Record<string, number>>({});
  const [bubble, setBubble] = useState<Pending | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [words, setWords] = useState("");
  const [general, setGeneral] = useState("");
  const [showAll, setShowAll] = useState(false);
  const open = comments.filter((c) => !c.resolved);
  const anchored = open.filter((c) => c.quote && tops[c.id] !== undefined);
  const stale = open.filter((c) => c.quote && tops[c.id] === undefined);
  const plain = open.filter((c) => !c.quote);
  const sig = open.map((c) => `${c.id}${c.quote}${c.prefix}${c.suffix}`).join("|");

  // highlights + where each one sits (read-only text: wrap the quote in <mark>; the editor draws its own marks)
  useLayoutEffect(() => {
    const root = page.current;
    if (!root) return;
    if (!editing) markQuotes(root, open.filter((c) => c.quote).map((c) => ({ id: c.id, quote: c.quote!, prefix: c.prefix, suffix: c.suffix })), active);
    const base = root.getBoundingClientRect().top, next: Record<string, number> = {};
    for (const c of open) { const el = root.querySelector(`[data-comment="${c.id}"]`); if (el) next[c.id] = el.getBoundingClientRect().top - base; }
    setTops((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
  }, [sig, active, editing, children]); // eslint-disable-line react-hooks/exhaustive-deps

  // stack the cards: each as high as its highlight, pushed down when it would overlap the one above
  useLayoutEffect(() => {
    let bottom = -GAP;
    const rows = [...anchored.map((c) => ({ id: c.id, top: tops[c.id] })), ...(pending ? [{ id: "new", top: pending.top }] : [])].sort((a, b) => a.top - b.top);
    for (const row of rows) { const el = cards.current[row.id]; if (!el) continue; const top = Math.max(row.top, bottom + GAP); el.style.setProperty("--top", `${top}px`); bottom = top + el.offsetHeight; }
  });

  const read = () => {
    const root = page.current, sel = window.getSelection();
    const quote = (sel?.toString() ?? "").split(/\n+/).map((l) => l.trim()).find(Boolean)?.slice(0, 300) ?? "";
    if (!root || editing || !canComment || !sel || sel.isCollapsed || !quote || !(root.contains(sel.anchorNode) || root.contains(sel.focusNode))) return setBubble(null);
    const all = textOf(root), found = all.indexOf(quote), at = Math.max(found, 0);
    const rect = sel.getRangeAt?.(0)?.getBoundingClientRect?.();
    setBubble({ anchor: { quote, prefix: found < 0 ? "" : all.slice(Math.max(0, at - CONTEXT), at), suffix: found < 0 ? "" : all.slice(at + quote.length, at + quote.length + CONTEXT) }, top: rect ? Math.max(0, rect.top - root.getBoundingClientRect().top) : 0 });
  };
  const click = (event: React.MouseEvent) => { const id = (event.target as HTMLElement).closest("mark[data-comment], [data-comment]")?.getAttribute("data-comment"); if (id) { setActive(id); cards.current[id]?.scrollIntoView?.({ block: "nearest" }); } };
  const jump = (id: string) => { setActive(id); const mark = page.current?.querySelector(`[data-comment="${id}"]`); mark?.scrollIntoView?.({ block: "center" }); mark?.classList.add("animate-pulse"); setTimeout(() => mark?.classList.remove("animate-pulse"), 900); };
  const post = async () => { if (await onSend(words, pending?.anchor ?? null)) { setWords(""); setPending(null); } };
  const sendGeneral = async () => { if (await onSend(general, null)) setGeneral(""); };
  const card = (c: PieceComment, extra = "") => (
    <article key={c.id} ref={(el) => { cards.current[c.id] = el; }} data-card={c.id} onClick={() => jump(c.id)} className={`rounded-md border bg-surface p-2 text-sm shadow-sm lg:absolute lg:left-0 lg:right-0 lg:top-[var(--top)] ${active === c.id ? "border-yellow-500" : "border-line"} ${extra}`}>
      <p><span className="font-medium">{c.by}</span> <span className="text-fg-muted">{stamp(c.at)}</span></p>
      <p className="whitespace-pre-wrap break-words">{c.text}</p>
      {canComment && !c.resolved ? <Button size="sm" variant="ghost" disabled={busy} onClick={(e) => { e.stopPropagation(); onResolve(c.id); }}>Resolve</Button> : null}
    </article>
  );
  const listed = (c: PieceComment) => (
    <li key={c.id} className={c.resolved || (c.quote && tops[c.id] === undefined) ? "opacity-70" : undefined}>
      <span className="font-medium">{c.by}</span> <span className="text-fg-muted">{stamp(c.at)}</span> {c.resolved ? <Tag color="green">Resolved</Tag> : null}{c.quote && tops[c.id] === undefined && !c.resolved ? <Tag color="amber" className="ml-1">text changed</Tag> : null}
      {c.quote ? <blockquote className="my-1 break-words border-l-2 border-line pl-2 text-fg-muted">{c.quote}</blockquote> : null}
      <p className="whitespace-pre-wrap break-words">{c.text}</p>
      {!c.resolved && canComment ? <Button size="sm" variant="ghost" disabled={busy} onClick={() => onResolve(c.id)}>Resolve</Button> : null}
    </li>
  );
  return (
    <section aria-label="Comments" className="flex flex-col gap-3 rounded-lg bg-surface-muted p-3 md:p-6">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_16rem]">
        <div ref={page} className="relative mx-auto w-full max-w-[860px] rounded-md bg-surface p-4 shadow-md md:p-8 [&_[aria-label='Draft preview']]:border-0 [&_[aria-label='Draft preview']]:bg-transparent [&_[aria-label='Draft preview']]:p-0" onMouseUp={read} onKeyUp={read} onClick={click}>
          {children}
          {bubble && !pending ? <div className="absolute right-2 z-10" ref={(el) => { if (el) el.style.top = `${bubble.top}px`; }}><Button size="sm" variant="primary" aria-label="Comment on this" onMouseDown={(e) => e.preventDefault()} onClick={() => { setPending(bubble); setBubble(null); window.getSelection()?.removeAllRanges(); }}>Comment</Button></div> : null}
        </div>
        <aside aria-label="Comment margin" className="relative flex flex-col gap-2 lg:block lg:min-h-full">
          {anchored.map((c) => card(c))}
          {pending ? (
            <div ref={(el) => { cards.current.new = el; }} className="rounded-md border border-yellow-500 bg-surface p-2 text-sm shadow-md lg:absolute lg:left-0 lg:right-0 lg:top-[var(--top)]">
              <p className="mb-1 break-words text-xs text-fg-muted">On: “{pending.anchor.quote}”</p>
              <Textarea autoFocus aria-label="Comment on the selected text" rows={3} value={words} onChange={(e) => setWords(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Escape") { setPending(null); setWords(""); } else if (e.key === "Enter" && !e.shiftKey && words.trim()) { e.preventDefault(); void post(); } }} />
              <div className="mt-1 flex gap-1"><Button size="sm" variant="primary" disabled={busy || !words.trim()} onClick={() => void post()}>Comment</Button><Button size="sm" variant="ghost" onClick={() => { setPending(null); setWords(""); }}>Cancel</Button></div>
            </div>
          ) : null}
        </aside>
      </div>
      {stale.length + plain.length > 0 ? <ul className="flex flex-col gap-2 text-sm">{[...stale, ...plain].map(listed)}</ul> : null}
      <div className="flex flex-col gap-1 text-sm">
        <button type="button" className="self-start text-brand underline" onClick={() => setShowAll(!showAll)}>All comments ({comments.length})</button>
        {showAll ? <ul className="flex flex-col gap-2">{comments.length ? comments.map(listed) : <li className="text-fg-muted">No comments yet. Select text in the draft and press Comment.</li>}</ul> : null}
        {canComment ? <div className="flex flex-col gap-1"><Textarea aria-label="Add a comment" rows={2} value={general} onChange={(e) => setGeneral(e.target.value)} /><div><Button size="sm" variant="primary" disabled={busy || !general.trim()} onClick={() => void sendGeneral()}>Comment</Button></div></div> : null}
      </div>
    </section>
  );
}
