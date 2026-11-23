/** An unfilled link placeholder the agent left in the words ("{UTM_LINK}"), with the space before it. */
export const UTM_TOKEN = /[ \t]*\{UTM_[A-Z_]*\}/g;
export const stripUtmToken = (text: string): string => text.replace(UTM_TOKEN, "");

/** Copy the approved text and return whether it worked (the clipboard first, a hidden text box as the fallback). */
export async function copyText(raw: string): Promise<boolean> {
  const text = stripUtmToken(raw); // a raw placeholder is never copied, so it cannot be posted by hand
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const box = document.createElement("textarea");
    box.value = text;
    document.body.appendChild(box);
    box.select();
    const done = document.execCommand("copy");
    box.remove();
    return done;
  }
}

/** The same words without Markdown marks (bold, italics, code, headings, a link keeps its words): "Copy text". "Copy as markdown" copies the draft as written. */
export interface NamedFile { id: string; name: string }
const IMAGE = /!\[([^\]]*)\]\(([^)\s]+)\)/g;
const CRM_FILE = /^crm-file:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;
/** An image in the text as words, for anything copied or read as text: a piece's own file (![alt](crm-file:<id>)) becomes [image: <its file name>] (else its description, else "image"), never the raw reference. With `all`, an https image too (plain text cannot carry a picture). */
export function imagesAsWords(markdown: string, files: NamedFile[] = [], all = false): string {
  return markdown.replace(IMAGE, (whole, alt: string, src: string) => {
    const id = CRM_FILE.exec(src)?.[1];
    if (id) return `[image: ${files.find((f) => f.id === id)?.name ?? (alt || "image")}]`;
    return all ? `[image: ${alt || "image"}]` : whole;
  });
}

export function plainText(markdown: string, files: NamedFile[] = []): string {
  return stripUtmToken(imagesAsWords(markdown, files, true))
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/(?<![*\w])\*(?!\s)(.+?)\*(?!\w)/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^#{1,6}\s+/gm, "");
}
