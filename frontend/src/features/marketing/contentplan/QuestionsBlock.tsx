import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button } from "@/shared/ui";
import { type QuestionsResult, type BriefSlot, useFindQuestions } from "./planApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be searched. Try again.");

/** Questions to answer: the long-tail questions people ask about the slot's topic, found when the author clicks (never by itself, a few searches a click on the team's daily limit). Picking one keeps it on the brief and the writer gets it. */
export function QuestionsBlock({ item, topic, questions, onChange }: { item: BriefSlot; topic: string | null; questions: string[]; onChange: (questions: string[]) => void }) {
  const find = useFindQuestions();
  const [result, setResult] = useState<QuestionsResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (item.project || item.slot_state === "triggered") return null;
  const typed = (topic ?? "").trim();
  const go = () => find.mutate(typed, { onSuccess: (r) => { setError(null); setResult(r); }, onError: (e) => setError(why(e)) });
  const add = (q: string) => onChange(questions.includes(q) ? questions : [...questions, q]);
  return (
    <section aria-label="Questions to answer" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Questions to answer</h3>
        <Button size="sm" variant="secondary" className="ml-auto" disabled={!typed} loading={find.isPending} onClick={go}>
          Find questions
        </Button>
      </div>
      <p className="text-xs text-fg-muted">{typed ? `Searches the questions people ask about “${typed}” on the web, Reddit and Quora.` : "Type a topic above first: the questions are searched for it."} Up to 3 searches a click; the team has {result?.daily_cap ?? 50} a day.</p>
      {questions.length ? (
        <ul className="flex flex-col gap-1" aria-label="Chosen questions">
          {questions.map((q) => (
            <li key={q} className="flex items-baseline gap-2 text-sm">
              <span>{q}</span>
              <button type="button" className="text-xs text-fg-muted underline" aria-label={`Remove: ${q}`} onClick={() => onChange(questions.filter((x) => x !== q))}>Remove</button>
            </li>
          ))}
        </ul>
      ) : null}
      {result?.items.length ? (
        <ul className="flex flex-col gap-1.5" aria-label="Questions found">
          {result.items.filter((i) => !questions.includes(i.question)).map((i) => (
            <li key={i.url} className="flex flex-wrap items-baseline gap-x-2 text-sm">
              <a className="text-accent hover:underline" href={i.url} target="_blank" rel="noreferrer">{i.question}</a>
              <span className="text-xs text-fg-muted">{i.source}{i.published ? ` · ${i.published}` : ""}</span>
              <button type="button" className="rounded-full border border-line px-2 py-0.5 text-xs hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-label={`Answer this: ${i.question}`} onClick={() => add(i.question)}>Answer this</button>
            </li>
          ))}
        </ul>
      ) : null}
      {result ? <p className="text-xs text-fg-muted">{result.note ? `${result.note} ` : ""}{result.calls_left_today} searches left today.</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
