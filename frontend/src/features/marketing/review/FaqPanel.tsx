import type { ContentPieceDetail } from "@/shared/api/generated/model";

/** The fields Row 3 added to the piece (gtm/modules/content/schemas.py, ContentPieceDetail.faq_items): not in the generated type yet. */
export interface FaqExtras {
  faq_items?: { question: string; answer: string }[];
}

/** An article's '## FAQ' read as up to five questions and answers for the website. Read-only: it is worked out from the text, which is never changed here. */
export function FaqPanel({ piece }: { piece: ContentPieceDetail }) {
  const items = (piece as ContentPieceDetail & FaqExtras).faq_items ?? [];
  if (piece.kind !== "article" || items.length === 0) return null;
  return (
    <section aria-label="FAQ for the website" className="rounded-md border border-border px-3 py-3">
      <h3 className="text-sm font-medium">FAQ for the website</h3>
      <p className="mb-2 text-sm text-fg-muted">Read from the '## FAQ' part of the text, up to five. Change the text to change these.</p>
      <dl className="flex flex-col gap-2">
        {items.map((item) => (
          <div key={item.question}>
            <dt className="break-words text-sm font-medium">{item.question}</dt>
            <dd className="break-words whitespace-pre-line text-sm text-fg-muted">{item.answer}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
