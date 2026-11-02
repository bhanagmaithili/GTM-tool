import { Slice } from "@tiptap/pm/model";
import { EditorContent, useEditor, useEditorState } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { Bold, Link2, List, ListOrdered } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";

import { cn } from "@/shared/lib/cn";
import { Button } from "./button";
import { Input } from "./form";
import type { MessageEditorHandle, MessageEditorProps } from "./MessageEditor";
import { fromDoc, toDoc } from "./messageFormat";

const LOOK =
  "min-w-0 px-2.5 py-1.5 text-sm break-words text-fg outline-none [&_a]:text-accent [&_a]:underline [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_p+p]:mt-3 [&_strong]:font-semibold [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5";

function fullUrl(typed: string): string | null {
  const url = typed.trim();
  if (!url) return null;
  return /^(https?:\/\/|mailto:)/i.test(url) ? url : `https://${url}`;
}

const MessageEditorCore = forwardRef<MessageEditorHandle, MessageEditorProps>(function MessageEditorCore({ id, value, onChange, onBlur, readOnly = false, minRows = 8, "aria-label": label, "data-tour": tour, className }, ref) {
  // What the editor last said, so its own change coming back as the value doesn't reset it under the cursor.
  const said = useRef(value);
  const [linking, setLinking] = useState<string | null>(null);
  const editor = useEditor({
    extensions: [
      // No fonts, colours or headings: it should look like a person wrote it.
      StarterKit.configure({
        blockquote: false, code: false, codeBlock: false, dropcursor: false, gapcursor: false, heading: false, horizontalRule: false, italic: false, strike: false, underline: false,
        link: { openOnClick: false, autolink: false, linkOnPaste: true, protocols: ["http", "https", "mailto"], HTMLAttributes: { rel: "noreferrer noopener", target: "_blank" } },
      }), // prettier-ignore
    ],
    content: toDoc(value),
    editable: !readOnly,
    editorProps: {
      attributes: { role: "textbox", "aria-multiline": "true", ...(id ? { id } : {}), ...(label ? { "aria-label": label } : {}), ...(tour ? { "data-tour": tour } : {}), class: LOOK, style: `min-height:${minRows * 1.25}rem` },
      // Pasted plain text keeps its lines, and is read as the stored form is.
      clipboardTextParser: (text, _context, _plain, view) => Slice.maxOpen(view.state.schema.nodeFromJSON(toDoc(text)).content),
    },
    onUpdate: ({ editor: changed }) => {
      const next = fromDoc(changed.getJSON());
      said.current = next;
      onChange(next);
    },
    onBlur: () => onBlur?.(),
  });
  const active = useEditorState({
    editor,
    selector: ({ editor: now }) => ({ bold: now?.isActive("bold") ?? false, link: now?.isActive("link") ?? false, bullets: now?.isActive("bulletList") ?? false, numbers: now?.isActive("orderedList") ?? false }),
  });

  useEffect(() => {
    if (editor && value !== said.current) {
      said.current = value;
      editor.commands.setContent(toDoc(value), { emitUpdate: false });
    }
  }, [value, editor]);
  useEffect(() => {
    editor?.setEditable(!readOnly, false);
  }, [editor, readOnly]);
  useImperativeHandle(ref, () => ({ focus: () => editor?.commands.focus(), insertAtCursor: (text) => editor?.chain().focus().insertContent(text).run() }), [editor]);

  const addLink = () => {
    const href = fullUrl(linking ?? "");
    if (editor && href) {
      if (editor.state.selection.empty && !editor.isActive("link")) {
        // Nothing's picked to put it on, so the address goes in as its own word.
        const joined = /\S$/.test(editor.state.selection.$from.nodeBefore?.text ?? "");
        editor.chain().focus().insertContent([...(joined ? [{ type: "text", text: " " }] : []), { type: "text", text: href, marks: [{ type: "link", attrs: { href } }] }]).run();
      } else {
        editor.chain().focus().extendMarkRange("link").setLink({ href }).run();
      }
    }
    setLinking(null);
  };
  const tool = (name: string, pressed: boolean, Icon: typeof Bold, run: () => void) => (
    <Button type="button" size="xs" variant="ghost" aria-label={name} title={name} aria-pressed={pressed} className={pressed ? "bg-surface-overlay text-fg" : undefined} onMouseDown={(event) => event.preventDefault()} onClick={run}>
      <Icon aria-hidden className="size-3.5" />
    </Button>
  );

  return (
    <div className={cn("flex min-w-0 flex-col rounded-md border border-line bg-surface focus-within:border-accent", className)}>
      {readOnly ? null : (
        <div role="toolbar" aria-label="Formatting" className="flex flex-wrap items-center gap-0.5 border-b border-line-subtle px-1 py-0.5">
          {tool("Bold", Boolean(active?.bold), Bold, () => editor?.chain().focus().toggleBold().run())}
          {tool("Link", Boolean(active?.link) || linking !== null, Link2, () => setLinking(linking === null ? String(editor?.getAttributes("link").href ?? "") : null))}
          {tool("Bullet list", Boolean(active?.bullets), List, () => editor?.chain().focus().toggleBulletList().run())}
          {tool("Numbered list", Boolean(active?.numbers), ListOrdered, () => editor?.chain().focus().toggleOrderedList().run())}
          {linking !== null ? (
            <span className="flex min-w-0 flex-1 basis-56 items-center gap-1 pl-1">
              <Input
                autoFocus
                aria-label="Link address"
                placeholder="https://"
                className="h-6 min-w-0 flex-1 text-xs"
                value={linking}
                onChange={(event) => setLinking(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    addLink();
                  } else if (event.key === "Escape") {
                    event.preventDefault();
                    event.stopPropagation();
                    setLinking(null);
                  }
                }}
              />
              <Button type="button" size="xs" onClick={addLink}>
                Add
              </Button>
              {active?.link ? (
                <Button
                  type="button"
                  size="xs"
                  variant="ghost"
                  onClick={() => {
                    editor?.chain().focus().extendMarkRange("link").unsetLink().run();
                    setLinking(null);
                  }}
                >
                  Remove
                </Button>
              ) : null}
            </span>
          ) : null}
        </div>
      )}
      <EditorContent editor={editor} className="max-h-[32rem] min-w-0 overflow-y-auto" />
    </div>
  );
});

export default MessageEditorCore;
