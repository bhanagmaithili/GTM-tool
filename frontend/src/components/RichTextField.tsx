import { lazy, Suspense, useMemo, useState } from "react";
import {
  Bold, Italic, List, ListOrdered, Link as LinkIcon,
  Code, Quote, Strikethrough, Heading2, Undo2, Redo2,
} from "lucide-react";
import { hasRichTextContent, sanitizeHtml, toEditorHtml } from "./richText";

// TipTap/ProseMirror made up most of the deal drawer's 535 KB chunk, yet most
// drawer opens only read the notes. Load the editor on the first edit.
const RichTextEditor = lazy(() => import("./RichTextEditor"));

interface RichTextFieldProps {
  value: string | null | undefined;
  /** Called with sanitized HTML whenever the editor blurs (see RichTextEditor). */
  onChange: (html: string) => void;
  placeholder?: string;
  minHeight?: number;
  contentClassName?: string;
  /** Accessible name for the note while it is shown read-only. */
  label?: string;
}

const TOOLBAR_ICONS = [Bold, Italic, Strikethrough, Code, null, Heading2, List, ListOrdered, Quote, LinkIcon, "spacer", Undo2, Redo2] as const;

// Same footprint as RichTextEditor's toolbar, inert, so swapping in the real
// editor does not shift the layout under the rep's click.
function StaticToolbar() {
  return (
    <div aria-hidden="true" style={{ display: "flex", flexWrap: "wrap", gap: 2, padding: "4px 6px", borderBottom: "1px solid #e3e9f2", background: "#fafbfd" }}>
      {TOOLBAR_ICONS.map((Icon, index) => {
        if (Icon === null) return <span key={index} style={{ width: 1, alignSelf: "stretch", background: "#e3e9f2", margin: "4px 4px" }} />;
        if (Icon === "spacer") return <span key={index} style={{ flex: 1 }} />;
        return (
          <span key={index} style={{ width: 28, height: 28, display: "inline-flex", alignItems: "center", justifyContent: "center", color: "#cbd5e1" }}>
            <Icon size={13} />
          </span>
        );
      })}
    </div>
  );
}

/**
 * A rich-text note that renders as sanitized HTML and becomes the TipTap
 * editor the first time it is focused or clicked. Drop-in for RichTextEditor.
 */
export default function RichTextField({ value, onChange, placeholder, minHeight = 120, contentClassName, label }: RichTextFieldProps) {
  const [editing, setEditing] = useState(false);
  const clean = useMemo(() => sanitizeHtml(toEditorHtml(value)), [value]);
  const empty = !hasRichTextContent(clean);

  const preview = (
    <div style={{ border: "1px solid #dbe6f2", borderRadius: 12, background: "#fff", overflow: "hidden" }}>
      <StaticToolbar />
      <div
        role="textbox"
        aria-multiline="true"
        aria-label={label ?? placeholder ?? "Note"}
        aria-placeholder={placeholder}
        tabIndex={editing ? -1 : 0}
        onFocus={() => setEditing(true)}
        onMouseDown={() => setEditing(true)}
        // The editor does not follow links on click (openOnClick: false);
        // neither does its preview.
        onClick={(event) => { if ((event.target as HTMLElement).closest("a")) event.preventDefault(); }}
        className={contentClassName}
        style={{ minHeight, padding: "10px 12px", fontSize: 13, color: "#16273d", lineHeight: 1.5, cursor: "text", outline: "none", wordBreak: "break-word" }}
      >
        {empty ? (
          <p style={{ margin: 0, color: "#9aa8b7" }}>{placeholder ?? "Start typing…"}</p>
        ) : (
          // Pre-sanitized; dangerouslySetInnerHTML is intentional.
          <div className="rte-display" dangerouslySetInnerHTML={{ __html: clean }} />
        )}
      </div>
    </div>
  );

  if (!editing) return preview;
  return (
    <Suspense fallback={preview}>
      <RichTextEditor
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        minHeight={minHeight}
        contentClassName={contentClassName}
        autoFocus
      />
    </Suspense>
  );
}
