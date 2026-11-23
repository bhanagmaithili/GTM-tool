import { ImageMarkdown } from "@/features/marketing/piecepage/ImageMarkdown";

/** A draft nobody here can edit, as words: Markdown is rendered (a **bold** is bold), never shown as stars. A JSON body stays in its box. */
export function PlainDraft({ text }: { text: string }) {
  return (
    <div aria-label="Draft preview" className="rounded-md border border-line bg-surface-raised p-3">
      <ImageMarkdown text={text} />
    </div>
  );
}
