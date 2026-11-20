import { useState } from "react";

import type { FaqIn, FaqPage, SuggestionRead } from "@/shared/api/generated/model";
import { acceptSuggestion, dismissSuggestion, mergeSuggestion } from "@/shared/api/generated/faqs/faqs";
import { Button, Field, Select, Textarea } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { FaqForm } from "./FaqForm";

type Run = (task: () => Promise<FaqPage>, done: string) => Promise<void>;

const asInput = (item: SuggestionRead): FaqIn => ({ question: item.question, answer: item.proposed_answer ?? "", product_area: "", motion: "", persona: "", workspace: item.workspace, reviewed: false });

/** Where the CRM found it: a client meeting, an email reply, or Zippy (which says who asked). */
const SOURCES: Record<string, string> = { meeting: "meeting", single_call: "meeting, asked in one call only", email_partner: "email", meeting_partner: "meeting", single_call_partner: "meeting, asked in one call only", email_mixed: "email", meeting_mixed: "meeting", single_call_mixed: "meeting, asked in one call only" };
const sourceOf = (item: SuggestionRead) => {
  const via = item.added_via;
  const what = via ? SOURCES[via] : "email";
  return what ? `Source: ${what}${via?.endsWith("_partner") ? " (Partnerships)" : via?.endsWith("_mixed") ? " (Sales and Partnerships)" : ""}.` : "";
};

function One({ item, view, busy, run }: { item: SuggestionRead; view: FaqPage; busy: boolean; run: Run }) {
  const [mode, setMode] = useState<"edit" | "merge" | null>(null);
  const [target, setTarget] = useState(view.faqs[0]?.id ?? "");
  const [merged, setMerged] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const answerOf = (id: string) => view.faqs.find((faq) => faq.id === id)?.answer ?? "";
  const text = merged ?? [answerOf(target), item.proposed_answer].filter(Boolean).join(" ");
  const risky = item.review_for.length > 0;
  return (
    <div className="flex flex-col gap-2 px-4 py-3">
      <p className="text-sm font-medium text-fg">{item.question}</p>
      <p className="text-xs text-fg-muted">Came up {item.asked_count} {item.asked_count === 1 ? "time" : "times"}.{item.added_via === "zippy" ? ` Added through Zippy${item.added_by ? ` by ${item.added_by}` : ""}.` : ""} <span data-testid="suggestion-source">{sourceOf(item)}</span></p>
      {item.needs_answer ? <p className="text-xs font-medium text-warning">NEEDS ANSWER: write one before it can be accepted.</p> : null}
      {risky ? <p className="text-xs font-medium text-warning">Needs a close look: it mentions {item.review_for.join(", ")}.</p> : null}
      <div>
        <p className="text-xs font-medium text-fg">Proposed answer</p>
        <p className="whitespace-pre-wrap text-sm text-fg-muted">{item.proposed_answer ?? "No answer yet: write one."}</p>
      </div>
      {item.rep_answers.length ? (
        <details className="text-xs text-fg-muted">
          <summary className="cursor-pointer">The rep answers it came from ({item.rep_answers.length})</summary>
          {item.rep_answers.map((answer, index) => (
            <p key={index} className="mt-1 whitespace-pre-wrap">{answer}</p>
          ))}
        </details>
      ) : null}
      {mode === "edit" ? (
        <FaqForm initial={asInput(item)} risky={item.review_for} saving={busy} saveLabel="Accept" onCancel={() => setMode(null)} onSave={(value) => void run(() => acceptSuggestion(item.id, value), "Added to Approved")} />
      ) : null}
      {mode === "merge" ? (
        <div className="flex flex-col gap-2">
          <Field label="Merge into">
            <Select aria-label="Merge into" value={target} onChange={(event) => { setTarget(event.target.value); setMerged(null); }}>
              {view.faqs.map((faq) => (
                <option key={faq.id} value={faq.id}>{faq.question}</option>
              ))}
            </Select>
          </Field>
          <Field label="Merged answer">
            <Textarea aria-label="Merged answer" rows={4} maxLength={1200} value={text} onChange={(event) => setMerged(event.target.value)} />
          </Field>
          {risky ? (
            <label className="flex items-start gap-2 text-sm text-warning">
              <input type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)} />
              <span>This mentions {item.review_for.join(", ")}. I&apos;ve checked this answer.</span>
            </label>
          ) : null}
          <div className="flex gap-2">
            <Button size="sm" variant="primary" disabled={busy || !target || !text.trim()} onClick={() => void run(() => mergeSuggestion(item.id, { faq_id: target, answer: text, reviewed: checked }), "Merged")}>Merge</Button>
            <Button size="sm" variant="ghost" onClick={() => setMode(null)}>Cancel</Button>
          </div>
        </div>
      ) : null}
      {mode === null ? (
        <div className="flex flex-wrap gap-2">
          {!risky ? (
            <Button size="sm" variant="primary" disabled={busy || !item.proposed_answer} onClick={() => void run(() => acceptSuggestion(item.id, asInput(item)), "Added to Approved")}>Accept</Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={() => setMode("edit")}>{risky ? "Check and accept" : "Edit then accept"}</Button>
          {view.faqs.length ? <Button size="sm" variant="ghost" onClick={() => setMode("merge")}>Merge into an FAQ</Button> : null}
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => dismissSuggestion(item.id), "Rejected. It won't be suggested again.")}>Reject for good</Button>
        </div>
      ) : null}
    </div>
  );
}

/** Questions clients asked more than once, found in replies with no AI, cleaned of anything naming a person. */
export function SuggestionsTab({ view, busy, run }: { view: FaqPage; busy: boolean; run: Run }) {
  return (
    <SettingsCard tour="faqs-suggestions" title="Suggestions" description="Questions clients asked more than once, with how a rep answered. Names, companies, emails, links and figures are left out, and anything unsure is dropped. Nothing here is used until you accept it.">
      {view.suggestions.length === 0 ? <p className="px-4 py-3 text-sm text-fg-muted">Nothing to suggest yet. The CRM looks once a day.</p> : null}
      {view.suggestions.map((item) => (
        <One key={item.id} item={item} view={view} busy={busy} run={run} />
      ))}
    </SettingsCard>
  );
}
