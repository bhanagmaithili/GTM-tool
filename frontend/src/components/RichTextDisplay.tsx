import { useMemo } from "react";
import { hasRichTextContent, sanitizeHtml } from "./richText";

/**
 * Read-only renderer for stored rich-text notes — sanitizes then injects.
 * DOMPurify only; the TipTap editor lives in RichTextEditor.tsx and is loaded
 * on demand by RichTextField.
 */
export default function RichTextDisplay({ html }: { html?: string | null }) {
  const clean = useMemo(() => sanitizeHtml(html ?? ""), [html]);
  if (!hasRichTextContent(clean)) {
    return <span style={{ color: "#94a3b8" }}>—</span>;
  }
  return (
    <div
      // Pre-sanitized; dangerouslySetInnerHTML is intentional.
      dangerouslySetInnerHTML={{ __html: clean }}
      className="rte-display"
      style={{ fontSize: 13, lineHeight: 1.55, color: "#1f2d3d", wordBreak: "break-word" }}
    />
  );
}
