import { ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useQueryClient } from "@tanstack/react-query";

import { addEventChecklistItem, changeEventChecklistItem, commentOnEventChecklistItem, generateEventChecklist, getEventChecklistSuggestionsQueryKey, tailorEventChecklist, useEventChecklistSuggestions } from "@/shared/api/generated/events/events";
import type { ChecklistItemNewStage, ChecklistItemView, ChecklistSuggestion } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatDateTime, formatDay, formatRelative } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, Input, Select, toast } from "@/shared/ui";
import { AddChecklistItemForm } from "./AddChecklistItemForm";
import { ITEM_STATUS_LABELS } from "./labels";
import { humanise } from "./logistics/shared";
import { StatusOptions } from "./logistics/Section";
import { SlotButton } from "./SlotRun";

const BUCKETS: { key: string; label: string }[] = [
  { key: "overdue", label: "Overdue" },
  { key: "due", label: "Due" },
  { key: "not_ready", label: "Not ready yet" },
  { key: "done", label: "Done" },
];
/** Closed items need nothing more from anyone. Not needed is the way to take a row off the list: rows are never deleted. */
const CLOSED = ["done", "covered_by_package", "not_needed"];
const HISTORY_LABELS: Record<string, string> = { status: "Status", reopened: "Reopened", reassigned: "Reassigned", comment: "Comment", nudge: "Reminder sent", escalation: "Escalated", handoff: "Handed over" };

/** A stored value as people read it: a known status by its label, a snake_case key made into words, a name left alone. */
function valueText(value: string): string {
  return ITEM_STATUS_LABELS[value] ?? (/^[a-z][a-z0-9]*(_[a-z0-9]+)+$/.test(value) ? humanise(value) : value);
}

function ItemHistory({ item }: { item: ChecklistItemView }) {
  const rows = item.history ?? [];
  if (!rows.length) return <p className="text-xs text-fg-muted">No changes yet.</p>;
  return (
    <ul className="mt-1 space-y-1.5 border-l border-line-subtle pl-3 text-xs text-fg-muted" aria-label={`History of ${item.label}`}>
      {rows.map((row) => {
        const change = [row.from_value, row.to_value].filter(Boolean).map((value) => valueText(String(value))).join(" to ");
        return (
          <li key={row.id} className="min-w-0 break-words">
            <span className="font-medium text-fg">{HISTORY_LABELS[row.kind] ?? humanise(row.kind)}</span>
            {change ? ` ${change}` : ""}
            {row.comment ? `: ${row.comment}` : ""}
            <span className="block">{row.actor?.name ?? (row.source === "alert" ? "The CRM" : "Someone")} · <span title={formatDateTime(row.at)}>{formatRelative(row.at)}</span></span>
          </li>
        );
      })}
    </ul>
  );
}

/** One group of items under a heading with its count; it folds away. Done starts folded. */
function Bucket({ id, label, count, defaultOpen, tone, children }: { id: string; label: string; count: number; defaultOpen: boolean; tone?: "danger"; children: ReactNode }) {
  const [open, setOpen] = useState(defaultOpen);
  const body = `checklist-${id}-body`;
  return (
    <div data-tour={`event-checklist-${id}`}>
      <h3 className="text-xs font-medium tracking-wide uppercase">
        <button type="button" aria-expanded={open} aria-controls={body} onClick={() => setOpen(!open)} className={cn("flex min-h-9 w-full items-center gap-2 text-left", tone === "danger" ? "text-danger" : "text-fg-muted")}>
          <ChevronDown aria-hidden className={cn("size-4 shrink-0 transition-transform", !open && "-rotate-90")} />
          <span>{label} ({count})</span>
        </button>
      </h3>
      <div id={body} hidden={!open}>{children}</div>
    </div>
  );
}

/** What the checklist agent suggested that the list does not hold yet. Nothing is added until a person adds it. */
function Suggestions({ eventId, canEdit, onAdded }: { eventId: string; canEdit: boolean; onAdded: () => void }) {
  const queryClient = useQueryClient();
  const { data } = useEventChecklistSuggestions(eventId, { query: { refetchInterval: (query) => (["queued", "running"].includes(query.state.data?.status ?? "") ? 6000 : false) } });
  const [skipped, setSkipped] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const rows = (data?.items ?? []).filter((row) => !skipped.includes(row.key));
  const add = async (row: ChecklistSuggestion) => {
    setBusy(row.key);
    try {
      await addEventChecklistItem(eventId, { stage: row.stage as ChecklistItemNewStage, label: row.title, required: row.required, due_date: row.due_date ?? undefined });
      await queryClient.invalidateQueries({ queryKey: getEventChecklistSuggestionsQueryKey(eventId) });
      onAdded();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    } finally {
      setBusy(null);
    }
  };
  if (data?.status === "failed" && data.error) return <p role="alert" className="min-w-0 break-words text-sm text-danger">The agent's last try failed: {data.error}</p>;
  if (!rows.length) return null;
  return (
    <div className="min-w-0 rounded-md border border-line bg-surface-overlay p-3" data-tour="event-checklist-suggestions">
      <h3 className="text-sm font-medium text-fg">Suggested by the agent ({rows.length})</h3>
      <p className="text-xs text-fg-muted">Nothing is added until you add it.</p>
      <ul className="mt-2 divide-y divide-line-subtle">
        {rows.map((row) => (
          <li key={row.key} className="flex min-w-0 flex-col gap-1.5 py-2 text-sm sm:flex-row sm:items-center">
            <div className="min-w-0 flex-1">
              <span className="break-words text-fg">{row.title}</span>
              <span className="block text-xs break-words text-fg-muted">Stage: {row.stage}{row.required ? " · Required" : ""}{row.owner_function ? ` · ${humanise(row.owner_function)}` : ""}{row.due_date ? ` · Due ${formatDay(row.due_date)}` : ""}</span>
            </div>
            {canEdit ? (
              <div className="flex gap-2">
                <Button size="sm" variant="primary" className="whitespace-nowrap" loading={busy === row.key} onClick={() => void add(row)}>Add to checklist</Button>
                <Button size="sm" variant="ghost" className="whitespace-nowrap" onClick={() => setSkipped([...skipped, row.key])}>Not now</Button>
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** What has to happen, grouped as overdue, due, not ready and done. Required items must be closed before their stage can close. */
export function ChecklistPanel({ eventId, canEdit, items, onChange, stageLabels }: { eventId: string; canEdit: boolean; items: ChecklistItemView[]; onChange: () => void; stageLabels?: Record<string, string> }) {
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [adding, setAdding] = useState(false);
  const queryClient = useQueryClient();
  const refreshSuggestions = () => queryClient.invalidateQueries({ queryKey: getEventChecklistSuggestionsQueryKey(eventId) });
  const run = async (work: () => Promise<unknown>) => {
    try {
      await work();
      onChange();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  return (
    <Card data-tour="event-checklist" className="min-w-0 lg:col-span-full">
      <CardHeader className="h-auto min-h-10 flex-wrap py-1.5" title="Checklist" actions={canEdit ? <div className="flex flex-wrap items-center gap-2"><Button size="sm" variant="primary" className="whitespace-nowrap" data-tour="event-checklist-add" onClick={() => setAdding(true)}>Add item</Button><Button size="sm" variant="secondary" className="whitespace-nowrap" onClick={() => run(() => generateEventChecklist(eventId))}>{items.length ? "Add missing items" : "Build the checklist"}</Button><span data-tour="event-checklist-tailor"><SlotButton slot="events.checklist" run={() => tailorEventChecklist(eventId)} refresh={refreshSuggestions} note="Asked. Suggestions show here when ready.">Tailor with agent</SlotButton></span></div> : undefined} />
      <CardBody className="min-w-0 space-y-4">
        {canEdit ? <p className="min-w-0 text-xs text-fg-muted">Rows can't be deleted. If one isn't needed for this event, use Not needed: it counts as done and closes its task.</p> : null}
        <Suggestions eventId={eventId} canEdit={canEdit} onAdded={onChange} />
        {canEdit && adding ? <AddChecklistItemForm eventId={eventId} onAdded={onChange} onCancel={() => setAdding(false)} /> : null}
        {items.length === 0 ? <p className="text-sm text-fg-muted">No checklist yet.</p> : null}
        {BUCKETS.map(({ key, label }) => {
          const rows = items.filter((item) => item.bucket === key);
          if (!rows.length) return null;
          return (
            <Bucket key={key} id={key} label={label} count={rows.length} defaultOpen={key !== "done"} tone={key === "overdue" ? "danger" : undefined}>
              <ul className="divide-y divide-line-subtle">
                {rows.map((item) => (
                  <li key={item.id} className="min-w-0 space-y-1.5 py-2 text-sm">
                    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="min-w-0 break-words text-fg">{item.label}</span>
                      {item.required ? <Badge tone="warning">Required</Badge> : null}
                      {item.owner_kind === "sales" ? <Badge>Sales</Badge> : null}
                    </div>
                    <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-fg-muted">
                      <span className="min-w-0 break-words">Stage: {stageLabels?.[item.stage] ?? item.stage}</span>
                      {item.group ? <span className="min-w-0 break-words">{item.group}</span> : null}
                      <span className="min-w-0 break-words">{item.owner?.name ?? "No owner"}</span>
                      {item.due_date ? <span className={cn(item.bucket === "overdue" && "font-medium text-danger")}>Due {formatDay(item.due_date)}</span> : null}
                      {item.bucket === "done" && item.done_at ? <span className="min-w-0 break-words">{item.status === "not_needed" ? "Marked not needed" : "Done"} {item.done_by ? `by ${item.done_by.name} ` : ""}{formatRelative(item.done_at)}</span> : null}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {canEdit ? (
                        <Select aria-label={`Status of ${item.label}`} value={item.status} onChange={(event) => run(() => changeEventChecklistItem(eventId, item.id, { status: event.target.value as "done" }))} className="w-full sm:w-auto sm:min-w-52">
                          <StatusOptions value={item.status} map={ITEM_STATUS_LABELS} />
                        </Select>
                      ) : <Badge>{ITEM_STATUS_LABELS[item.status] ?? humanise(item.status)}</Badge>}
                      {canEdit && !CLOSED.includes(item.status) ? <Button size="sm" variant="secondary" className="whitespace-nowrap" aria-label={`Mark ${item.label} as not needed`} onClick={() => run(() => changeEventChecklistItem(eventId, item.id, { status: "not_needed" }))}>Not needed</Button> : null}
                      <Button size="sm" variant="secondary" className="whitespace-nowrap" aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? null : item.id)}>History</Button>
                    </div>
                    {open === item.id ? (
                      <div className="mt-1 min-w-0">
                        <ItemHistory item={item} />
                        {canEdit ? (
                          <form className="mt-2 flex flex-col gap-2 sm:flex-row" onSubmit={(event) => { event.preventDefault(); run(async () => { await commentOnEventChecklistItem(eventId, item.id, { text }); setText(""); }); }}>
                            <Input aria-label={`Comment on ${item.label}`} placeholder="Add a comment" value={text} onChange={(event) => setText(event.target.value)} className="min-w-0 sm:max-w-md" />
                            <Button size="sm" type="submit" className="whitespace-nowrap" disabled={!text.trim()}>Comment</Button>
                          </form>
                        ) : null}
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </Bucket>
          );
        })}
      </CardBody>
    </Card>
  );
}
