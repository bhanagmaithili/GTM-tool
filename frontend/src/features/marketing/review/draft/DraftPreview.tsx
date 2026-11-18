import { Fragment } from "react";

import { Markdown } from "@/features/zippy/Markdown";
import type { Draft } from "./parseDraft";
import { stripSourceTags as clean } from "./stripSourceTags";

const PATH: Record<string, string> = { page: "", article: "blog/", comparison_page: "compare/" };
/** A section whose heading is just FAQ / FAQs / Frequently asked questions: the questions show once, from faq[], so the Preview leaves this one out. */
const isFaqHeading = (heading: string) => /^\s*(?:faqs?|frequently asked questions)\s*[?:]?\s*$/i.test(heading);
const escape = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Text with the quoted passages the Checker flagged marked. A quote that is not found is left to the Checker panel. */
export function Marked({ text, highlights }: { text: string; highlights: string[] }) {
  const quotes = highlights.map((quote) => quote.trim()).filter((quote) => quote.length > 3 && text.includes(quote));
  if (!quotes.length) return <>{text}</>;
  return (
    <>
      {text.split(new RegExp(`(${quotes.map(escape).join("|")})`)).map((part, index) => (
        <Fragment key={index}>{quotes.includes(part) ? <mark className="rounded bg-warning/20 px-0.5">{part}</mark> : part}</Fragment>
      ))}
    </>
  );
}

/** A read-only view of the draft: the headline, the answer first, each section, the questions and answers, the call to action, and how it may look in search. */
export function DraftPreview({ draft, kind, highlights: rawHighlights = [] }: { draft: Draft; kind: string; highlights?: string[] }) {
  const highlights = rawHighlights.map(clean);
  const flagged = (value: string) => highlights.some((quote) => quote.trim().length > 3 && value.includes(quote.trim()));
  const url = `beacon.li/${PATH[kind] ?? ""}${draft.slug || "…"}`;
  return (
    <article aria-label="Draft preview" className="flex flex-col gap-4 rounded-md border border-border-subtle p-4">
      <div className="rounded-md bg-surface-raised p-3 text-sm" aria-label="How it may look in search">
        <p className="truncate text-xs text-fg-muted">{url}</p>
        <p className="text-base font-medium text-brand">{clean(draft.metaTitle || draft.h1) || "No title yet"}</p>
        <p className="text-fg-muted">{clean(draft.metaDescription) || "No description yet"}</p>
      </div>
      {draft.h1 ? <h2 className="text-xl font-semibold">{clean(draft.h1)}</h2> : null}
      {draft.answerFirst ? (
        <p className="text-base">
          <Marked text={clean(draft.answerFirst)} highlights={highlights} />
        </p>
      ) : null}
      {draft.sections.filter((section) => !(draft.faq.length && isFaqHeading(section.heading))).map((section, index) => (
        <section key={index} aria-label={section.heading || `Section ${index + 1}`}>
          {section.heading ? <h3 className="mb-1 text-base font-medium">{clean(section.heading)}</h3> : null}
          {flagged(clean(section.body)) ? (
            <p className="whitespace-pre-wrap text-sm">
              <Marked text={clean(section.body)} highlights={highlights} />
            </p>
          ) : (
            <div className="text-sm">
              <Markdown text={clean(section.body)} />
            </div>
          )}
        </section>
      ))}
      {draft.faq.length ? (
        <section aria-label="Questions and answers">
          <h3 className="mb-1 text-base font-medium">Questions and answers</h3>
          <dl className="flex flex-col gap-2 text-sm">
            {draft.faq.map((item, index) => (
              <div key={index}>
                <dt className="font-medium">{clean(item.q)}</dt>
                <dd className="text-fg-muted">
                  <Marked text={clean(item.a)} highlights={highlights} />
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}
      {draft.cta ? <p className="rounded-md bg-brand-soft px-3 py-2 text-sm font-medium">Call to action: {clean(draft.cta)}</p> : null}
    </article>
  );
}
