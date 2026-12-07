import { Tag } from "@/shared/ui";
import type { ResearchKeyword, WebSource } from "./researchApi";

const PRIMARY = "high";

/** The research in one place: the title, the Primary and Secondary keywords, the questions and the sources found. On Research it is what the person approves; in Plan the same view is read only, so the brief
 * is written from it and the research is not done twice. */
export function ResearchSummary({ topic, keywords, questions, sources }: { topic: string | null; keywords: ResearchKeyword[]; questions: string[]; sources: WebSource[] }) {
  const primary = keywords.filter((k) => (k.priority ?? "").toLowerCase() === PRIMARY);
  const secondary = keywords.filter((k) => (k.priority ?? "").toLowerCase() !== PRIMARY);
  const kept = sources.filter((s) => s.kept !== false);
  const list = (title: string, items: ResearchKeyword[]) =>
    items.length ? (
      <div className="flex flex-wrap items-center gap-1" aria-label={title}>
        <span className="text-xs font-medium text-fg-muted">{title}:</span>
        {items.map((k) => <Tag key={k.keyword} color="gray">{k.keyword}</Tag>)}
      </div>
    ) : null;
  return (
    <section aria-label="Research summary" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <p className="text-sm">Title: {topic ? <strong>{topic}</strong> : <span className="text-fg-muted">not chosen yet</span>}</p>
      {keywords.length ? <>{list("Primary keywords", primary)}{list("Secondary keywords", secondary)}</> : <p className="text-sm text-fg-muted">No keywords yet.</p>}
      <div>
        <p className="text-xs font-medium text-fg-muted">Questions to answer</p>
        {questions.length ? <ul className="list-disc pl-5 text-sm">{questions.map((q) => <li key={q}>{q}</li>)}</ul> : <p className="text-sm text-fg-muted">None chosen.</p>}
      </div>
      <div>
        <p className="text-xs font-medium text-fg-muted">Who ranks and sources</p>
        {kept.length ? (
          <ul className="flex flex-col gap-0.5 text-sm">
            {kept.map((s) => <li key={s.url}><a className="text-accent hover:underline" href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a></li>)}
          </ul>
        ) : <p className="text-sm text-fg-muted">None found yet.</p>}
      </div>
    </section>
  );
}
