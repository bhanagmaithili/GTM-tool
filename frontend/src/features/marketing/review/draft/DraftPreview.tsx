import { Fragment } from "react";

import { ImageMarkdown as Markdown } from "@/features/marketing/piecepage/ImageMarkdown";
import type { Draft } from "./parseDraft";
import { dropRouteLinks, isRouteName } from "./routeLinks";
import { stripSourceTags } from "./stripSourceTags";

/** What a reader sees of the draft's words: no source tags, and no link to a route name (/demo_request) that goes nowhere. */
const clean = (value: string) => dropRouteLinks(stripSourceTags(value));

/** The same words without Markdown marks (bold, italic, code stars; a link keeps its words): for an answer shown as plain text with the Checker's passage marked, where the stars would otherwise show. */
const unmark = (value: string) => value.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\*\*(.+?)\*\*/g, "$1").replace(/(?<![*\w])\*(?!\s)(.+?)\*(?!\w)/g, "$1").replace(/`([^`]+)`/g, "$1");

const PATH: Record<string, string> = { page: "", article: "blog/", comparison_page: "compare/" };
/** A section whose heading is just FAQ / FAQs / Frequently asked questions: the questions show once, from faq[], so the Preview leaves this one out. */
const isFaqHeading = (heading: string) => /^\s*(?:faqs?|frequently asked questions)\s*[?:]?\s*$/i.test(heading);
/** Where a call to action's route leads, when it is an address (https://…) or a path (/demo, on the website); anything else is shown as words only. */
const hrefOf = (route: string) => (isRouteName(route) ? null : /^https?:\/\/\S+$/i.test(route.trim()) ? route.trim() : /^\/(?!\/)\S*$/.test(route.trim()) ? `https://beacon.li${route.trim()}` : null);
/** Loose, as the website write reads it: 'Top of page', 'After intro' and 'after_answer' sit right after the answer; 'End of page', bottom or anything else goes last. */
const isEarly = (position: string) => {
  const said = String(position ?? "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  if (["end", "bottom", "last", "footer", "close", "closing"].some((word) => said.split("_").includes(word))) return false;
  return ["top", "start", "intro", "beginning", "answer", "first", "header"].some((word) => said.includes(word));
};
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

/** For comparing a call to action's sentence with the page's words: no source tags, lower case, spaces collapsed, end punctuation ignored. */
const norm = (value: string) => clean(value).toLowerCase().replace(/\s+/g, " ").trim().replace(/^[\s.!?:;,]+|[\s.!?:;,]+$/g, "");

function CtaBlocks({ blocks }: { blocks: Draft["ctaBlocks"] }) {
  return (
    <>
      {blocks.map((block, index) => {
        const href = hrefOf(block.route);
        return (
          <p key={index} aria-label="Call to action" className="rounded-md bg-brand-soft px-3 py-2 text-sm font-medium">
            Call to action:{" "}
            {href ? (
              <a href={href} target="_blank" rel="noopener noreferrer" className="text-brand underline">
                {clean(block.text)}
              </a>
            ) : (
              clean(block.text)
            )}
          </p>
        );
      })}
    </>
  );
}

/** A comparison's summary table: a real table (words and the source tags taken out), or its words when the agent wrote it as text. A source address is a link. */
function SummaryTable({ table }: { table: Draft["table"] }) {
  if (!table) return null;
  if (typeof table === "string") return <Markdown text={clean(table)} />;
  return (
    <section aria-label="At a glance">
      <h3 className="mb-1 text-base font-medium">At a glance</h3>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr>
              {table.head.map((cellHead, index) => (
                <th key={index} className="border-b border-border px-2 py-1 font-medium">
                  {cellHead}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {row.map((value, index) => (
                  <td key={index} className="border-b border-border px-2 py-1 align-top">
                    {table.head[index] === "Source" && /^https?:\/\/\S+$/i.test(value) ? (
                      <a href={value} target="_blank" rel="noopener noreferrer" className="text-brand underline">
                        Source
                      </a>
                    ) : (
                      clean(value)
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** A read-only view of the draft: the headline, the answer first, each section, the questions and answers, the call to action, and how it may look in search. */
export function DraftPreview({ draft, kind, highlights: rawHighlights = [] }: { draft: Draft; kind: string; highlights?: string[] }) {
  const highlights = rawHighlights.map(clean);
  const flagged = (value: string) => highlights.some((quote) => quote.trim().length > 3 && value.includes(quote.trim()));
  /** Words as a reader sees them: a passage the Checker flagged is marked (as plain words); otherwise Markdown, so a link is a link and never raw [words](address). */
  const words = (value: string) =>
    flagged(value) ? (
      <p className="whitespace-pre-wrap">
        <Marked text={unmark(value)} highlights={highlights.map(unmark)} />
      </p>
    ) : (
      <Markdown text={value} />
    );
  const pageWords = norm([draft.answerFirst, ...draft.sections.map((section) => section.body)].join(" "));
  const ctaBlocks = draft.ctaBlocks.filter((block) => !norm(block.text) || !pageWords.includes(norm(block.text))); // a call to action whose sentence is already in the page is not shown twice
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
        <div className="text-base">{words(clean(draft.answerFirst))}</div>
      ) : null}
      <CtaBlocks blocks={ctaBlocks.filter((block) => isEarly(block.position))} />
      <SummaryTable table={draft.table} />
      {draft.sections.filter((section) => !(draft.faq.length && isFaqHeading(section.heading))).map((section, index) => (
        <section key={index} aria-label={section.heading || `Section ${index + 1}`}>
          {section.heading ? <h3 className="mb-1 text-base font-medium">{clean(section.heading)}</h3> : null}
          <div className="text-sm">{words(clean(section.body))}</div>
        </section>
      ))}
      {draft.parts.map((part) => (
        <section key={part.heading} aria-label={part.heading}>
          <h3 className="mb-1 text-base font-medium">{part.heading}</h3>
          <div className="text-sm">{words(clean(part.text))}</div>
        </section>
      ))}
      {draft.lastVerified ? <p className="text-xs text-fg-muted">Last verified: {draft.lastVerified}</p> : null}
      {draft.faq.length ? (
        <section aria-label="Questions and answers">
          <h3 className="mb-1 text-base font-medium">Questions and answers</h3>
          <dl className="flex flex-col gap-2 text-sm">
            {draft.faq.map((item, index) => (
              <div key={index}>
                <dt className="font-medium">{clean(item.q)}</dt>
                <dd className="text-fg-muted">{words(clean(item.a))}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}
      {draft.cta && !draft.ctaObject ? <p className="rounded-md bg-brand-soft px-3 py-2 text-sm font-medium">Call to action: {clean(draft.cta)}</p> : null}
      <CtaBlocks blocks={ctaBlocks.filter((block) => !isEarly(block.position))} />
    </article>
  );
}
