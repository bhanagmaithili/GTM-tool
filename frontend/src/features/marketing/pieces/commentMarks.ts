import { Extension } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";

import { findQuote, type Quote } from "./anchor";

export interface CommentMark extends Quote { id: string }
export interface MarkState { items: CommentMark[]; active: string | null }
export const MARK_CLASS = "rounded-sm bg-yellow-200/70 dark:bg-yellow-500/30 cursor-pointer";
export const ACTIVE_CLASS = "rounded-sm bg-yellow-400/80 dark:bg-yellow-500/60 cursor-pointer";
const key = new PluginKey("commentMarks");

/** Highlights every open comment's quote in the editor with a ProseMirror decoration (nothing is written to the document). Dispatch a transaction with meta "commentMarks" to redraw when the comments change. */
export const commentMarks = (get: () => MarkState) => Extension.create({
  name: "commentMarks",
  addProseMirrorPlugins() {
    return [new Plugin({ key, props: { decorations(state) {
      const { items, active } = get();
      if (!items.length) return null;
      let text = "";
      const at: number[] = []; // document position of each character; -1 for the line break between blocks
      state.doc.descendants((node, pos) => {
        if (node.isText) for (let i = 0; i < (node.text ?? "").length; i += 1) { at.push(pos + i); text += node.text![i]; }
        else if (node.isBlock && text && !text.endsWith("\n")) { at.push(-1); text += "\n"; }
      });
      const found = items.flatMap((item) => {
        const i = findQuote(text, item);
        const from = i < 0 ? -1 : at[i], last = i < 0 ? -1 : at[i + item.quote.length - 1];
        return from < 0 || last < 0 ? [] : [Decoration.inline(from, last + 1, { class: item.id === active ? ACTIVE_CLASS : MARK_CLASS, "data-comment": item.id })];
      });
      return DecorationSet.create(state.doc, found);
    } } })];
  },
});
