import { useState } from "react";

import { changeEventChecklistItem, commentOnEventChecklistItem, generateEventChecklist } from "@/shared/api/generated/events/events";
import type { ChecklistItemView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay, formatRelative } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, Input, Select, toast } from "@/shared/ui";
import { AddChecklistItemForm } from "./AddChecklistItemForm";
import { ITEM_STATUS_LABELS } from "./labels";
import { StatusOptions } from "./logistics/Section";

const BUCKETS: { key: string; label: string }[] = [
  { key: "overdue", label: "Overdue" },
  { key: "due", label: "Due" },
  { key: "not_ready", label: "Not ready yet" },
  { key: "done", label: "Done" },
];
const HISTORY_LABELS: Record<string, string> = { status: "Status", reopened: "Reopened", reassigned: "Reassigned", comment: "Comment", nudge: "Reminder sent", escalation: "Escalated", handoff: "Handed over" };

function ItemHistory({ item }: { item: ChecklistItemView }) {
  const rows = item.history ?? [];
  if (!rows.length) return null;
  return (
    <ul className="mt-1 space-y-0.5 border-l border-line-subtle pl-3 text-xs text-fg-muted" aria-label={`History of ${item.label}`}>
      {rows.map((row) => (
        <li key={row.id}>
          <span className="font-medium">{HISTORY_LABELS[row.kind] ?? row.kind}</span>
          {row.from_value || row.to_value ? ` ${[row.from_value, row.to_value].filter(Boolean).join(" to ")}` : ""}
          {row.comment ? `: ${row.comment}` : ""} · {row.actor?.name ?? (row.source === "alert" ? "The CRM" : "Someone")} · {formatRelative(row.at)}
        </li>
      ))}
    </ul>
  );
}

/** What has to happen, grouped as overdue, due, not ready and done. Required items must be closed before their stage can close. */
export function ChecklistPanel({ eventId, canEdit, items, onChange }: { eventId: string; canEdit: boolean; items: ChecklistItemView[]; onChange: () => void }) {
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
    <Card data-tour="event-checklist" className="lg:col-span-2">
      <CardHeader title="Checklist" actions={canEdit ? <div className="flex gap-1"><Button size="sm" variant="ghost" data-tour="event-checklist-add" onClick={() => setAdding(true)}>Add item</Button><Button size="sm" variant="ghost" onClick={() => run(() => generateEventChecklist(eventId))}>{items.length ? "Add missing items" : "Build the checklist"}</Button></div> : undefined} />
      <CardBody className="space-y-4">
        {canEdit && adding ? <AddChecklistItemForm eventId={eventId} onAdded={onChange} onCancel={() => setAdding(false)} /> : null}
        {items.length === 0 ? <p className="text-sm text-fg-muted">No checklist yet.</p> : null}
        {BUCKETS.map(({ key, label }) => {
          const rows = items.filter((item) => item.bucket === key);
          if (!rows.length) return null;
          return (
            <div key={key}>
              <h3 className="mb-1 text-xs font-medium tracking-wide text-fg-muted uppercase">{label} ({rows.length})</h3>
              <ul className="divide-y divide-line-subtle">
                {rows.map((item) => (
                  <li key={item.id} className="py-1.5 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="min-w-0 flex-1">
                        {item.label} {item.required ? <Badge tone="warning">Required</Badge> : null} {item.owner_kind === "sales" ? <Badge>Sales</Badge> : null}
                        <span className="block text-xs text-fg-muted">
                          {[item.stage, item.group, item.owner?.name, item.due_date ? `due ${formatDay(item.due_date)}` : null, item.bucket === "done" && item.done_at ? `done ${item.done_by ? `by ${item.done_by.name} ` : ""}${formatRelative(item.done_at)}` : null].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      <Button size="sm" variant="ghost" aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? null : item.id)}>History</Button>
                      {canEdit ? (
                        <Select aria-label={`Status of ${item.label}`} value={item.status} onChange={(event) => run(() => changeEventChecklistItem(eventId, item.id, { status: event.target.value as "done" }))} className="w-auto min-w-52">
                          <StatusOptions value={item.status} map={ITEM_STATUS_LABELS} />
                        </Select>
                      ) : <Badge>{ITEM_STATUS_LABELS[item.status] ?? item.status}</Badge>}
                    </div>
                    {open === item.id ? (
                      <div className="mt-1">
                        <ItemHistory item={item} />
                        {canEdit ? (
                          <form className="mt-1 flex gap-2" onSubmit={(event) => { event.preventDefault(); run(async () => { await commentOnEventChecklistItem(eventId, item.id, { text }); setText(""); }); }}>
                            <Input aria-label={`Comment on ${item.label}`} placeholder="Add a comment" value={text} onChange={(event) => setText(event.target.value)} className="max-w-md" />
                            <Button size="sm" type="submit" disabled={!text.trim()}>Comment</Button>
                          </form>
                        ) : null}
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </CardBody>
    </Card>
  );
}
