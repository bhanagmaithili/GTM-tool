import type { Editor } from "@tiptap/react";
import { Bold, Image as ImageIcon, Italic, Link as LinkIcon, List, ListOrdered, Minus, Quote, Redo2, RemoveFormatting, Table, Undo2, type LucideIcon } from "lucide-react";

import { Button } from "@/shared/ui";

type Mode = "rich" | "source";

/** The one-row toolbar: a text-style menu, then marks, link, lists, quote, table, rule, undo and redo, clear formatting; the Markdown source switch at the end. Sticky while the page scrolls; when the width is short it wraps onto a second row (never clipped, no sideways scroll). Only what Framer's reader renders: no underline, colour or alignment (they cannot be stored as Markdown). */
export function EditorToolbar({ editor, label, mode, setMode, onLink, onImage }: { editor: Editor | null; label: string; mode: Mode; setMode: (mode: Mode) => void; onLink: () => void; onImage?: () => void }) {
  const run = (command: (chain: ReturnType<Editor["chain"]>) => { run: () => boolean }) => editor && command(editor.chain().focus()).run();
  const on = (name: string, attrs?: Record<string, unknown>) => Boolean(editor?.isActive(name, attrs));
  const style = on("heading", { level: 2 }) ? "h2" : on("heading", { level: 3 }) ? "h3" : "p";
  const icon = (name: string, hint: string, Icon: LucideIcon, active: boolean | undefined, action: () => void, off = false) => (
    <Button key={name} size="icon" variant="ghost" className="shrink-0" aria-label={name} title={hint} aria-pressed={active} disabled={off} onClick={action}><Icon aria-hidden /></Button>
  );
  return (
    <div className="sticky top-0 z-10 mx-auto flex w-full max-w-[860px] flex-wrap items-center gap-x-2 gap-y-1 rounded-md border border-line bg-surface-raised px-1 py-1">
      {mode === "rich" ? (
        <div role="toolbar" aria-label={`${label} formatting`} className="flex flex-wrap items-center gap-1">
          <select aria-label="Text style" title="Text style" className="h-7 shrink-0 rounded-md border border-line bg-surface px-1 text-sm" value={style}
            onChange={(e) => run((c) => (e.target.value === "p" ? c.setParagraph() : c.setHeading({ level: e.target.value === "h2" ? 2 : 3 })))}>
            <option value="p">Paragraph</option><option value="h2">Heading 2</option><option value="h3">Heading 3</option>
          </select>
          {icon("Bold", "Bold (Ctrl/Cmd+B)", Bold, on("bold"), () => run((c) => c.toggleBold()))}
          {icon("Italic", "Italic (Ctrl/Cmd+I)", Italic, on("italic"), () => run((c) => c.toggleItalic()))}
          {icon("Link", "Link (Ctrl/Cmd+K)", LinkIcon, on("link"), onLink)}
          {onImage ? icon("Image", "Image from a web address (https)", ImageIcon, undefined, onImage) : null}
          {icon("Bullets", "Bulleted list", List, on("bulletList"), () => run((c) => c.toggleBulletList()))}
          {icon("Numbered", "Numbered list", ListOrdered, on("orderedList"), () => run((c) => c.toggleOrderedList()))}
          {icon("Quote", "Quote", Quote, on("blockquote"), () => run((c) => c.toggleBlockquote()))}
          {icon("Table", "Table (3 by 3)", Table, undefined, () => run((c) => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true })))}
          {icon("Rule", "Horizontal rule", Minus, undefined, () => run((c) => c.setHorizontalRule()))}
          {icon("Undo", "Undo (Ctrl/Cmd+Z)", Undo2, undefined, () => run((c) => c.undo()), !editor?.can().undo())}
          {icon("Redo", "Redo (Ctrl/Cmd+Shift+Z)", Redo2, undefined, () => run((c) => c.redo()), !editor?.can().redo())}
          {icon("Clear formatting", "Clear formatting", RemoveFormatting, undefined, () => run((c) => c.unsetAllMarks().clearNodes()))}
        </div>
      ) : null}
      <div role="group" aria-label={`${label} view`} className="ml-auto flex shrink-0 gap-1">
        <Button size="sm" aria-label="Rich text" aria-pressed={mode === "rich"} onClick={() => setMode("rich")}>Rich</Button>
        <Button size="sm" aria-label="Markdown source" aria-pressed={mode === "source"} onClick={() => setMode("source")}>Source</Button>
      </div>
    </div>
  );
}
