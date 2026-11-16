import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getEventResultsQueryKey, setEventGoals } from "@/shared/api/generated/events/events";
import type { EventResults, Goals } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, toast } from "@/shared/ui";
import { cleanAmount, isCurrencyCode } from "../spendLines";

interface Draft { meetings: string; demos: string; pipeline_amount: string; pipeline_currency: string; cost_target: string; cost_currency: string }
const draftOf = (g: Goals): Draft => ({ meetings: g.meetings == null ? "" : String(g.meetings), demos: g.demos == null ? "" : String(g.demos), pipeline_amount: g.pipeline_amount ?? "", pipeline_currency: g.pipeline_currency ?? "", cost_target: g.cost_target ?? "", cost_currency: g.cost_currency ?? "" });
const whole = (text: string) => /^\d{1,6}$/.test(text.trim());

/** The goals as one column of fields. An empty field clears that goal. A money goal needs its currency (any three letters); nothing is converted. */
export function GoalsForm({ eventId, goals, onDone }: { eventId: string; goals: Goals; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(draftOf(goals));
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const set = (key: keyof Draft) => (event: { target: { value: string } }) => setDraft((prev) => ({ ...prev, [key]: key.endsWith("currency") ? event.target.value.toUpperCase() : event.target.value }));
  const money = (amount: string, currency: string) => (amount.trim() && !cleanAmount(amount) ? "An amount such as 50000 or 1200.50" : amount.trim() && !isCurrencyCode(currency) ? "Add a three-letter currency" : currency.trim() && !isCurrencyCode(currency) ? "Three letters, such as GBP" : undefined);
  const problems = {
    meetings: draft.meetings.trim() && !whole(draft.meetings) ? "A whole number" : undefined,
    demos: draft.demos.trim() && !whole(draft.demos) ? "A whole number" : undefined,
    pipeline: money(draft.pipeline_amount, draft.pipeline_currency),
    cost: money(draft.cost_target, draft.cost_currency),
  };
  const save = async () => {
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    setSaving(true);
    try {
      const next: EventResults = await setEventGoals(eventId, {
        meetings: draft.meetings.trim() ? Number(draft.meetings) : null, demos: draft.demos.trim() ? Number(draft.demos) : null,
        pipeline_amount: draft.pipeline_amount.trim() ? cleanAmount(draft.pipeline_amount) : null, pipeline_currency: draft.pipeline_currency.trim().toUpperCase() || null,
        cost_target: draft.cost_target.trim() ? cleanAmount(draft.cost_target) : null, cost_currency: draft.cost_currency.trim().toUpperCase() || null,
      });
      queryClient.setQueryData(getEventResultsQueryKey(eventId), next);
      toast.success("Goals saved");
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <form aria-label="Edit goals" data-tour="event-results-goals-form" className="flex min-w-0 flex-col gap-3 rounded-md border border-line-subtle p-3" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <div className="flex flex-wrap gap-3">
        <Field label="Meetings goal" error={tried ? problems.meetings : undefined} className="min-w-0 flex-1 basis-40"><Input className="w-full" inputMode="numeric" value={draft.meetings} onChange={set("meetings")} /></Field>
        <Field label="Demos goal" error={tried ? problems.demos : undefined} className="min-w-0 flex-1 basis-40"><Input className="w-full" inputMode="numeric" value={draft.demos} onChange={set("demos")} /></Field>
      </div>
      <div className="flex flex-wrap gap-3">
        <Field label="Pipeline goal" error={tried ? problems.pipeline : undefined} className="min-w-0 flex-1 basis-40"><Input className="w-full" inputMode="decimal" value={draft.pipeline_amount} onChange={set("pipeline_amount")} placeholder="50000" /></Field>
        <Field label="Pipeline currency" className="min-w-0 flex-1 basis-40"><Input className="w-full uppercase" maxLength={3} value={draft.pipeline_currency} onChange={set("pipeline_currency")} placeholder="GBP" /></Field>
      </div>
      <div className="flex flex-wrap gap-3">
        <Field label="Cost target" error={tried ? problems.cost : undefined} className="min-w-0 flex-1 basis-40"><Input className="w-full" inputMode="decimal" value={draft.cost_target} onChange={set("cost_target")} placeholder="3000" /></Field>
        <Field label="Cost currency" className="min-w-0 flex-1 basis-40"><Input className="w-full uppercase" maxLength={3} value={draft.cost_currency} onChange={set("cost_currency")} placeholder="GBP" /></Field>
      </div>
      <p className="text-xs text-fg-muted">Leave a field empty for no goal. Each money goal keeps its own currency; nothing is converted.</p>
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" size="sm" className="w-full sm:w-auto" onClick={onDone}>Cancel</Button>
        <Button type="submit" size="sm" variant="primary" className="w-full sm:w-auto" loading={saving}>Save goals</Button>
      </div>
    </form>
  );
}
