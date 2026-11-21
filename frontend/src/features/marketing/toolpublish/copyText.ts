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
export function plainText(markdown: string): string {
  return stripUtmToken(markdown)
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/(?<![*\w])\*(?!\s)(.+?)\*(?!\w)/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^#{1,6}\s+/gm, "");
}
