import { EditorContent, useEditor, type Editor } from "@tiptap/react";
import { useEffect, useRef, useState, type MutableRefObject } from "react";

import { Button, Input, Textarea } from "@/shared/ui";
import { EditorToolbar } from "./EditorToolbar";
import { CANVAS, CANVAS_SHORT, CANVAS_TALL, cleanPastedHtml, wordCount } from "./editorStyle";
import { commentMarks, type MarkState } from "./commentMarks";
import type { ResolveImage } from "./crmImage";
import { readMarkdown, richExtensions } from "./richMarkdown";

type Props = {
  label: string;
  value: string;
  onChange: (markdown: string) => void;
  /** Test hook: receives the editor instance. */
  editorRef?: MutableRefObject<Editor | null>;
  /** A short canvas for a section body inside the structured Edit tab; the piece page keeps the tall one. */
  compact?: boolean;
  /** Open comments to highlight in the text (the piece page); the quote is found again by its words, nothing is written to the document. */
  marks?: MarkState;
  /** Draws a piece's own image (crm-file:<id>); without it only https images show. */
  resolveImage?: ResolveImage;
  /** The piece's image files the Image button can place ("crm-file:<id>"). */
  imageFiles?: { id: string; name: string }[];
};

/** One text field of a piece, edited as rich text with a "Markdown source" tab beside it. The stored text is Markdown. Opening a field never rewrites it: the text changes only when the person types in the rich box (cleaned for Framer on every change) or in the source box. */
export function RichTextField({ label, value, onChange, editorRef, compact = false, marks, resolveImage, imageFiles = [] }: Props) {
  const resolveRef = useRef(resolveImage);
  resolveRef.current = resolveImage;
  const markRef = useRef<MarkState>(marks ?? { items: [], active: null });
  markRef.current = marks ?? markRef.current;
  const [mode, setMode] = useState<"rich" | "source">("rich");
  const [linking, setLinking] = useState<string | null>(null);
  const [imaging, setImaging] = useState<{ file: string; src: string; alt: string; error?: string } | null>(null);
  const last = useRef(value);
  const editor = useEditor({
    extensions: [...richExtensions((src) => (resolveRef.current ? resolveRef.current(src) : Promise.resolve(/^https:\/\/\S+$/i.test(src) ? src : null))), commentMarks(() => markRef.current)],
    content: value,
    contentType: "markdown",
    editorProps: {
      attributes: { "aria-label": label, class: `${CANVAS} ${compact ? CANVAS_SHORT : CANVAS_TALL}` },
      transformPastedHTML: cleanPastedHtml, // paste keeps the words, not the other program's styles
      handleKeyDown: (_view, event) => (event.key.toLowerCase() === "k" && (event.ctrlKey || event.metaKey) ? (event.preventDefault(), setLinking(""), true) : false),
    },
    onUpdate: ({ editor: e }) => {
      const next = readMarkdown(e);
      last.current = next;
      onChange(next);
    },
  });
  useEffect(() => {
    if (editorRef) editorRef.current = editor;
  }, [editor, editorRef]);
  useEffect(() => {
    if (marks && editor && !editor.isDestroyed) editor.view.dispatch(editor.state.tr.setMeta("commentMarks", true)); // redraw the highlights when the comments change
  }, [editor, marks]);
  // Text changed from outside (the source box, "Replace with the agent's original draft"): show it, without writing it back.
  useEffect(() => {
    if (editor && value !== last.current) {
      last.current = value;
      editor.commands.setContent(value, { contentType: "markdown", emitUpdate: false });
    }
  }, [editor, value]);

  const applyLink = () => {
    const href = (linking ?? "").trim();
    if (editor) {
      if (href) editor.chain().focus().extendMarkRange("link").setLink({ href }).run();
      else editor.chain().focus().extendMarkRange("link").unsetLink().run();
    }
    setLinking(null);
  };

  const putImage = () => {
    const chosen = imageFiles.find((f) => f.id === imaging?.file);
    const src = chosen ? `crm-file:${chosen.id}` : (imaging?.src ?? "").trim();
    if (!chosen && !/^https:\/\/[^\s]+$/i.test(src)) return setImaging({ file: "", src, alt: imaging?.alt ?? "", error: "An image needs a web address that starts with https://." });
    editor?.chain().focus().setImage({ src, alt: (imaging?.alt ?? "").trim() || (chosen?.name ?? "").replace(/\.[a-z0-9]+$/i, "") }).run();
    setImaging(null);
  };

  return (
    <div className="flex flex-col gap-1">
      <EditorToolbar editor={editor} label={label} mode={mode} setMode={setMode} onLink={() => setLinking(String(editor?.getAttributes("link").href ?? ""))} onImage={() => setImaging({ file: imageFiles[0]?.id ?? "", src: "", alt: "" })} />
      {mode === "source" ? (
        <Textarea aria-label={`${label} (Markdown source)`} rows={16} className="resize-y" value={value} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <>
          {linking !== null ? (
            <div className="flex gap-1">
              <Input aria-label="Link address" value={linking} onChange={(event) => setLinking(event.target.value)} />
              <Button onClick={applyLink}>Apply link</Button>
              <Button onClick={() => setLinking(null)}>Cancel</Button>
            </div>
          ) : null}
          {imaging ? (
            <div className="flex flex-col gap-1 rounded-md border border-line p-2">
              <div className="flex flex-wrap gap-1">
                {imageFiles.length > 0 ? (
                  <select aria-label="Image source" className="h-8 rounded-md border border-line bg-surface px-1 text-sm" value={imaging.file} onChange={(event) => setImaging({ ...imaging, file: event.target.value, error: undefined })}>
                    {imageFiles.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                    <option value="">A web address (https)</option>
                  </select>
                ) : null}
                {imaging.file ? null : <Input aria-label="Image address" placeholder="https://…" value={imaging.src} onChange={(event) => setImaging({ ...imaging, src: event.target.value, error: undefined })} />}
                <Input aria-label="Image description (alt text)" placeholder="What the image shows" value={imaging.alt} onChange={(event) => setImaging({ ...imaging, alt: event.target.value })} />
                <Button onClick={putImage}>Insert image</Button>
                <Button onClick={() => setImaging(null)}>Cancel</Button>
              </div>
              {imaging.error ? <p role="alert" className="text-sm text-danger">{imaging.error}</p> : <p className="text-xs text-fg-muted">{imageFiles.length === 0 && resolveImage ? "Attach a file on this piece first (Attachments, Add files) to pick it from here. " : ""}{imaging.file ? "One of this piece's own files: it shows here from the CRM and is sent to the website or email only when you create the draft there." : "Shown from its web address; nothing is uploaded."} It appears in the text as ![description](address).</p>}
            </div>
          ) : null}
          <EditorContent editor={editor} />
        </>
      )}
      <p className="text-xs text-fg-muted" aria-live="polite">{wordCount(value)} words</p>
    </div>
  );
}
