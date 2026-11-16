import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { addEventSpendLine, changeEventSpendLine, getListEventSpendLinesQueryKey, removeEventSpendLine } from "@/shared/api/generated/events/events";
import type { SpendLine, SpendLineCreate, SpendLines } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Button, Field, Input, Select, toast } from "@/shared/ui";
import { cleanAmount, isCurrencyCode, moneyText } from "./spendLines";

const CURRENCY_HINTS = ["USD", "GBP", "EUR", "INR", "AED", "CAD", "AUD", "SGD"];

interface Draft { description: string; category: string; amount: string; currency: string; vendor: string; spent_on: string; approval_id: string }
const EMPTY: Draft = { description: "", category: "", amount: "", currency: "USD", vendor: "", spent_on: "", approval_id: "" };
const draftOf = (line: SpendLine): Draft => ({ description: line.description, category: line.category ?? "", amount: line.amount, currency: line.currency, vendor: line.vendor ?? "", spent_on: line.spent_on ?? "", approval_id: line.approval_id ?? "" });

/** One line's fields in one full-width column. The category and currency boxes suggest values but take any text (a currency: any three letters). */
function LineForm({ initial, data, label, onSave, onCancel }: { initial: Draft; data: SpendLines; label: string; onSave: (draft: Draft) => Promise<void>; onCancel: () => void }) {
  const [draft, setDraft] = useState(initial);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const set = (key: keyof Draft) => (event: { target: { value: string } }) => setDraft((prev) => ({ ...prev, [key]: event.target.value }));
  const problems = {
    description: draft.description.trim() ? undefined : "Say what the money is for",
    amount: cleanAmount(draft.amount) ? undefined : "An amount above zero, such as 1200 or 1200.50",
    currency: isCurrencyCode(draft.currency) ? undefined : "Three letters, such as USD, GBP or INR",
  };
  const choices: Record<string, string> = { "": "Not linked to a request", ...Object.fromEntries((data.approvals ?? []).map((a) => [a.id, a.label])) };
  if (draft.approval_id && !(draft.approval_id in choices)) choices[draft.approval_id] = "A linked request";
  const submit = async () => {
    setTried(true);
    if (Object.values(problems).some(Boolean)) return;
    setSaving(true);
    try {
      await onSave(draft);
    } finally {
      setSaving(false);
    }
  };
  return (
    <form aria-label={label} data-tour="event-spend-form" className="flex min-w-0 flex-col gap-3 rounded-md border border-line-subtle p-3" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      <Field label="Description" error={tried ? problems.description : undefined}><Input className="w-full" value={draft.description} maxLength={300} onChange={set("description")} placeholder="Booth frame and graphics" /></Field>
      <Field label="Category (optional)">
        <Input className="w-full" list="spend-categories" value={draft.category} maxLength={60} onChange={set("category")} placeholder="Pick one or type your own" />
      </Field>
      <datalist id="spend-categories">{(data.categories ?? []).map((c) => <option key={c} value={c} />)}</datalist>
      <div className="flex flex-wrap gap-3">
        <Field label="Amount" error={tried ? problems.amount : undefined} className="min-w-0 flex-1 basis-40"><Input className="w-full" inputMode="decimal" value={draft.amount} onChange={set("amount")} placeholder="1200.50" /></Field>
        <Field label="Currency" error={tried ? problems.currency : undefined} className="min-w-0 flex-1 basis-40">
          <Input className="w-full uppercase" list="spend-currencies" value={draft.currency} maxLength={3} onChange={(e) => setDraft((prev) => ({ ...prev, currency: e.target.value.toUpperCase() }))} placeholder="USD" />
        </Field>
      </div>
      <datalist id="spend-currencies">{CURRENCY_HINTS.map((c) => <option key={c} value={c} />)}</datalist>
      <div className="flex flex-wrap gap-3">
        <Field label="Vendor (optional)" className="min-w-0 flex-1 basis-40"><Input className="w-full" value={draft.vendor} maxLength={160} onChange={set("vendor")} /></Field>
        <Field label="Date (optional)" className="min-w-0 flex-1 basis-40"><Input className="w-full" type="date" value={draft.spent_on} onChange={set("spent_on")} /></Field>
      </div>
      <Field label="Approval request (optional)">
        <Select className="w-full" value={draft.approval_id} onChange={set("approval_id")}>{Object.entries(choices).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</Select>
      </Field>
      <p className="text-xs text-fg-muted">Every line keeps its own currency. Nothing is converted, paid or sent.</p>
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" size="sm" className="w-full sm:w-auto" onClick={onCancel}>Cancel</Button>
        <Button type="submit" size="sm" variant="primary" className="w-full sm:w-auto" loading={saving}>Save line</Button>
      </div>
    </form>
  );
}

const body = (draft: Draft): SpendLineCreate => ({
  description: draft.description.trim(), amount: cleanAmount(draft.amount) as string, currency: draft.currency.trim().toUpperCase(),
  category: draft.category.trim() || null, vendor: draft.vendor.trim() || null, spent_on: draft.spent_on || null, approval_id: draft.approval_id || null,
});

/**
 * An event's spend lines: a plain list, each line in its own currency with a total per currency (never added together or converted).
 * Entered lines are not approved spend: approved and pending figures come from the approval requests only. Changes are recorded in the history below.
 */
export function SpendLinesPanel({ eventId, data }: { eventId: string; data: SpendLines }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const put = (next: SpendLines) => queryClient.setQueryData(getListEventSpendLinesQueryKey(eventId), next);
  const run = async (work: () => Promise<SpendLines>, done: string) => {
    try {
      put(await work());
      toast.success(done);
      setAdding(false);
      setEditing(null);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  const lines = data.lines ?? [];
  return (
    <div className="flex min-w-0 flex-col gap-3" data-tour="event-spend-lines">
      <div className="flex min-w-0 flex-col gap-1">
        <p className="text-xs text-fg-muted">Total per currency, kept apart and never converted. These are entered lines, not approved spend.</p>
        {(data.totals ?? []).length ? (
          <ul className="flex flex-wrap gap-2" aria-label="Totals per currency" data-tour="event-spend-line-totals">
            {data.totals.map((t) => <li key={t.currency} className="rounded-md bg-surface-raised px-2 py-1 text-sm font-medium tabular-nums">{moneyText(t.amount_cents / 100, t.currency)}</li>)}
          </ul>
        ) : <p className="text-sm text-fg-muted">No spend lines yet.</p>}
      </div>
      {lines.length ? (
        <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
          {lines.map((line) => (
            <li key={line.id} className="min-w-0 px-3 py-2">
              {editing === line.id ? (
                <LineForm label={`Edit ${line.description}`} initial={draftOf(line)} data={data} onCancel={() => setEditing(null)} onSave={(d) => run(() => changeEventSpendLine(eventId, line.id, body(d)), "Line saved")} />
              ) : (
                <div className="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-1">
                  <div className="min-w-0 flex-1 basis-56">
                    <p className="break-words text-sm font-medium text-fg">{line.description}</p>
                    <p className="break-words text-xs text-fg-muted">{[line.category, line.vendor, line.spent_on ? formatDay(line.spent_on) : null].filter(Boolean).join(" · ") || "No category, vendor or date"}</p>
                    {line.approval_label ? <p className="break-words text-xs text-fg-muted">Request: {line.approval_label}</p> : null}
                  </div>
                  <div className="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-x-2">
                    <p className="text-sm font-medium tabular-nums">{moneyText(Number(line.amount), line.currency)}</p>
                    {data.can_edit ? (
                      <div className="flex gap-1">
                        <Button size="sm" variant="ghost" aria-label={`Edit ${line.description}`} onClick={() => { setAdding(false); setEditing(line.id); }}>Edit</Button>
                        <Button size="sm" variant="ghost" aria-label={`Remove ${line.description}`} onClick={() => { void run(() => removeEventSpendLine(eventId, line.id), "Line removed"); }}>Remove</Button>
                      </div>
                    ) : null}
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {data.can_edit ? (
        adding ? <LineForm label="New spend line" initial={EMPTY} data={data} onCancel={() => setAdding(false)} onSave={(d) => run(() => addEventSpendLine(eventId, body(d)), "Line added")} />
          : <div><Button size="sm" variant="secondary" onClick={() => { setEditing(null); setAdding(true); }}>Add a spend line</Button></div>
      ) : null}
      {(data.history ?? []).length ? (
        <details className="min-w-0 text-sm">
          <summary className="cursor-pointer text-fg-muted">History ({data.history.length})</summary>
          <ul className="mt-2 flex flex-col gap-1">
            {data.history.map((item) => <li key={item.id} className="break-words text-xs text-fg-muted">{formatDay(item.at)} · {item.by?.name ?? "Someone"} · {item.text}</li>)}
          </ul>
        </details>
      ) : null}
    </div>
  );
}
