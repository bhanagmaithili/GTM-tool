import { ACTIVE_CLASS, MARK_CLASS } from "../pieces/commentMarks";
import { findQuote, type Quote } from "../pieces/anchor";

const nodesOf = (root: HTMLElement): Text[] => {
  const out: Text[] = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) out.push(n as Text);
  return out;
};
/** The words of a rendered draft as one string (what a reader selects), for finding a quote and for taking its prefix and suffix. */
export const textOf = (root: HTMLElement) => nodesOf(root).map((n) => n.data).join("");

export function clearMarks(root: HTMLElement) {
  root.querySelectorAll("mark[data-comment]").forEach((m) => { const p = m.parentNode!; while (m.firstChild) p.insertBefore(m.firstChild, m); p.removeChild(m); });
  root.normalize();
}

/** Wraps each open comment's quote in a <mark> in the rendered (read-only) draft; returns the ids that were found. A quote across bold or link pieces is wrapped piece by piece. Call it again after every change: it clears the old marks first. */
export function markQuotes(root: HTMLElement, items: (Quote & { id: string })[], active: string | null): Set<string> {
  clearMarks(root);
  const found = new Set<string>();
  for (const item of items) {
    const nodes = nodesOf(root);
    const at = findQuote(nodes.map((n) => n.data).join(""), item);
    if (at < 0) continue;
    found.add(item.id);
    let start = 0;
    for (const node of nodes) {
      const end = start + node.data.length, a = Math.max(at, start), b = Math.min(at + item.quote.length, end);
      if (a < b) {
        const range = document.createRange();
        range.setStart(node, a - start);
        range.setEnd(node, b - start);
        const mark = document.createElement("mark");
        mark.dataset.comment = item.id;
        mark.className = item.id === active ? ACTIVE_CLASS : MARK_CLASS;
        range.surroundContents(mark);
      }
      start = end;
    }
  }
  return found;
}
