import { ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";

import { changeEventChecklistItem, commentOnEventChecklistItem, generateEventChecklist } from "@/shared/api/generated/events/events";
import type { ChecklistItemView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatDateTime, formatDay, formatRelative } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, Input, Select, toast } from "@/shared/ui";
import { AddChecklistItemForm } from "./AddChecklistItemForm";
import { ITEM_STATUS_LABELS } from "./labels";
import { humanise } from "./logistics/shared";
import { StatusOptions } from "./logistics/Section";

const BUCKETS: { key: string; label: string }[] = [
  { key: "overdue", label: "Overdue" },
  { key: "due", label: "Due" },
  { key: "not_ready", label: "Not ready yet" },
  { key: "done", label: "Done" },
];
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

/** What has to happen, grouped as overdue, due, not ready and done. Required items must be closed before their stage can close. */
export function ChecklistPanel({ eventId, canEdit, items, onChange, stageLabels }: { eventId: string; canEdit: boolean; items: ChecklistItemView[]; onChange: () => void; stageLabels?: Record<string, string> }) {
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [adding, setAdding] = useState(false);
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
      <CardHeader className="h-auto min-h-10 flex-wrap py-1.5" title="Checklist" actions={canEdit ? <div className="flex flex-wrap gap-2"><Button size="sm" variant="primary" className="whitespace-nowrap" data-tour="event-checklist-add" onClick={() => setAdding(true)}>Add item</Button><Button size="sm" variant="secondary" className="whitespace-nowrap" onClick={() => run(() => generateEventChecklist(eventId))}>{items.length ? "Add missing items" : "Build the checklist"}</Button></div> : undefined} />
      <CardBody className="min-w-0 space-y-4">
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
                      {item.bucket === "done" && item.done_at ? <span className="min-w-0 break-words">Done {item.done_by ? `by ${item.done_by.name} ` : ""}{formatRelative(item.done_at)}</span> : null}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {canEdit ? (
                        <Select aria-label={`Status of ${item.label}`} value={item.status} onChange={(event) => run(() => changeEventChecklistItem(eventId, item.id, { status: event.target.value as "done" }))} className="w-full sm:w-auto sm:min-w-52">
                          <StatusOptions value={item.status} map={ITEM_STATUS_LABELS} />
                        </Select>
                      ) : <Badge>{ITEM_STATUS_LABELS[item.status] ?? humanise(item.status)}</Badge>}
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
