import DOMPurify from "dompurify";

/**
 * Rich-text helpers that do not need the editor. Kept apart from
 * RichTextEditor.tsx so read-only views and the deal drawer can sanitize and
 * compare notes without pulling TipTap/ProseMirror (~400 KB) into their chunk.
 */

export function sanitizeHtml(input: string): string {
  if (!input) return "";
  return DOMPurify.sanitize(input, {
    USE_PROFILES: { html: true },
    ALLOWED_ATTR: ["href", "target", "rel", "class", "title"],
    FORBID_TAGS: ["script", "style", "iframe", "object", "embed"],
  });
}

const HTML_TAG = /<[a-z][\s\S]*>/i;

export function looksLikeHtml(value: string): boolean {
  return HTML_TAG.test(value);
}

/** Older notes are plain text; render them as the editor would load them. */
export function plainTextToHtml(value: string): string {
  return `<p>${value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\n/g, "<br>")}</p>`;
}

/** Stored note (HTML or legacy plain text) as editor-shaped HTML. */
export function toEditorHtml(value: string | null | undefined): string {
  if (!value) return "";
  return looksLikeHtml(value) ? value : plainTextToHtml(value);
}

function normalizeRichText(value: string | null | undefined): string {
  return toEditorHtml(value).replace(/<p>\s*<\/p>/gi, "").trim();
}

/**
 * True when an editor's output says the same as the stored note. The editor
 * reports on every blur; comparing first means focusing a note and leaving
 * it does not PATCH the deal (and broadcast a board refresh to every tab).
 */
export function sameRichText(a: string | null | undefined, b: string | null | undefined): boolean {
  return normalizeRichText(a) === normalizeRichText(b);
}

/** True when sanitized HTML has visible text, not just empty paragraphs. */
export function hasRichTextContent(cleanHtml: string): boolean {
  return cleanHtml
    .replace(/<p>\s*<\/p>/gi, "")
    .replace(/<br\s*\/?>/gi, "")
    .replace(/&nbsp;/g, "")
    .trim().length > 0;
}
