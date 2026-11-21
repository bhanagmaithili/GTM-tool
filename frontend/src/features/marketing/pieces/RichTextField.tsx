import { EditorContent, useEditor, type Editor } from "@tiptap/react";
import { useEffect, useRef, useState, type MutableRefObject } from "react";

import { Button, Input, Textarea } from "@/shared/ui";
import { readMarkdown, richExtensions } from "./richMarkdown";

type Props = {
  label: string;
  value: string;
  onChange: (markdown: string) => void;
  /** Test hook: receives the editor instance. */
  editorRef?: MutableRefObject<Editor | null>;
};

/** One text field of a piece, edited as rich text with a "Markdown source" tab beside it. The stored text is Markdown. Opening a field never rewrites it: the text changes only when the person types in the rich box (cleaned for Framer on every change) or in the source box. */
export function RichTextField({ label, value, onChange, editorRef }: Props) {
  const [mode, setMode] = useState<"rich" | "source">("rich");
  const [linking, setLinking] = useState<string | null>(null);
  const last = useRef(value);
  const editor = useEditor({
    extensions: richExtensions(),
    content: value,
    contentType: "markdown",
    editorProps: { attributes: { "aria-label": label, class: "min-h-24 rounded-md border border-border-subtle p-2 focus:outline-none" } },
    onUpdate: ({ editor: e }) => {
      const next = readMarkdown(e);
      last.current = next;
      onChange(next);
    },
  });
  useEffect(() => {
    if (editorRef) editorRef.current = editor;
  }, [editor, editorRef]);
  // Text changed from outside (the source box, "Replace with the agent's original draft"): show it, without writing it back.
  useEffect(() => {
    if (editor && value !== last.current) {
      last.current = value;
      editor.commands.setContent(value, { contentType: "markdown", emitUpdate: false });
    }
  }, [editor, value]);

  const run = (command: (chain: ReturnType<Editor["chain"]>) => { run: () => boolean }) => editor && command(editor.chain().focus()).run();
  const on = (name: string, attrs?: Record<string, unknown>) => Boolean(editor?.isActive(name, attrs));
  const applyLink = () => {
    const href = (linking ?? "").trim();
    if (editor) {
      if (href) editor.chain().focus().extendMarkRange("link").setLink({ href }).run();
      else editor.chain().focus().extendMarkRange("link").unsetLink().run();
    }
    setLinking(null);
  };

  return (
    <div className="flex flex-col gap-1">
      <div role="group" aria-label={`${label} view`} className="flex gap-1">
        <Button aria-pressed={mode === "rich"} onClick={() => setMode("rich")}>Rich text</Button>
        <Button aria-pressed={mode === "source"} onClick={() => setMode("source")}>Markdown source</Button>
      </div>
      {mode === "source" ? (
        <Textarea aria-label={`${label} (Markdown source)`} rows={8} value={value} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <>
          <div role="toolbar" aria-label={`${label} formatting`} className="flex flex-wrap gap-1">
            <Button aria-pressed={on("heading", { level: 2 })} onClick={() => run((c) => c.toggleHeading({ level: 2 }))}>Heading 2</Button>
            <Button aria-pressed={on("heading", { level: 3 })} onClick={() => run((c) => c.toggleHeading({ level: 3 }))}>Heading 3</Button>
            <Button aria-pressed={on("bold")} onClick={() => run((c) => c.toggleBold())}>Bold</Button>
            <Button aria-pressed={on("italic")} onClick={() => run((c) => c.toggleItalic())}>Italic</Button>
            <Button aria-pressed={on("link")} onClick={() => setLinking(String(editor?.getAttributes("link").href ?? ""))}>Link</Button>
            <Button aria-pressed={on("bulletList")} onClick={() => run((c) => c.toggleBulletList())}>Bullets</Button>
            <Button aria-pressed={on("orderedList")} onClick={() => run((c) => c.toggleOrderedList())}>Numbered</Button>
            <Button aria-pressed={on("blockquote")} onClick={() => run((c) => c.toggleBlockquote())}>Quote</Button>
            <Button onClick={() => run((c) => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true }))}>Table</Button>
            <Button onClick={() => run((c) => c.setHorizontalRule())}>Rule</Button>
          </div>
          {linking !== null ? (
            <div className="flex gap-1">
              <Input aria-label="Link address" value={linking} onChange={(event) => setLinking(event.target.value)} />
              <Button onClick={applyLink}>Apply link</Button>
              <Button onClick={() => setLinking(null)}>Cancel</Button>
            </div>
          ) : null}
          <EditorContent editor={editor} />
        </>
      )}
    </div>
  );
}
