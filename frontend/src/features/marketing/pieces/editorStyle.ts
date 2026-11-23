/** The writing canvas looks like the published page: a readable column (the available width, up to about 860px), comfortable line height, real heading sizes, list bullets, a bar on a quote, borders on a table. */
export const CANVAS = [
  "mx-auto w-full max-w-[860px] resize-y overflow-auto rounded-md border border-line bg-surface p-4 text-[15px] leading-7 focus:outline-none",
  "[&_p]:my-3 [&_h2]:mt-8 [&_h2]:mb-2 [&_h2]:text-2xl [&_h2]:font-semibold [&_h2]:leading-tight [&_h3]:mt-6 [&_h3]:mb-2 [&_h3]:text-xl [&_h3]:font-semibold",
  "[&_ul]:my-3 [&_ul]:list-disc [&_ul]:pl-6 [&_ol]:my-3 [&_ol]:list-decimal [&_ol]:pl-6 [&_li]:my-1 [&_li_p]:my-0",
  "[&_blockquote]:my-4 [&_blockquote]:border-l-4 [&_blockquote]:border-line [&_blockquote]:pl-4 [&_blockquote]:text-fg-muted",
  "[&_table]:my-4 [&_table]:w-full [&_table]:border-collapse [&_td]:border [&_td]:border-line [&_td]:p-2 [&_th]:border [&_th]:border-line [&_th]:bg-surface-muted [&_th]:p-2 [&_th]:text-left",
  "[&_a]:text-brand [&_a]:underline [&_hr]:my-6 [&_hr]:border-line",
].join(" ");
export const CANVAS_TALL = "min-h-[60vh]"; // the piece page: a tall writing area even when the draft is empty
export const CANVAS_SHORT = "min-h-40"; // a section body inside the structured Edit tab

/** Pasted text keeps its words and structure, not the other program's look: styles, classes, fonts and wrapper spans are dropped. */
export const cleanPastedHtml = (html: string) => html.replace(/\s(?:style|class|id|face|color|bgcolor|width|height)="[^"]*"/gi, "").replace(/<\/?(?:span|font|div|meta|o:p)\b[^>]*>/gi, "");

export const wordCount = (text: string) => (text.trim() ? text.trim().split(/\s+/).length : 0);
