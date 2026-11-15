import { changeEventChecklistItem, generateEventChecklist } from "@/shared/api/generated/events/events";
import type { ChecklistItemView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, Select, toast } from "@/shared/ui";
import { ITEM_STATUS_LABELS } from "./labels";

/** What has to happen, by stage. Required items must be closed before their stage can close. */
export function ChecklistPanel({ eventId, canEdit, items, stages, onChange }: { eventId: string; canEdit: boolean; items: ChecklistItemView[]; stages: string[]; onChange: () => void }) {
  const run = async (work: () => Promise<unknown>) => {
    try {
      await work();
      onChange();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  return (
    <Card data-tour="event-checklist">
      <CardHeader title="Checklist" actions={canEdit ? <Button size="sm" variant="ghost" onClick={() => run(() => generateEventChecklist(eventId))}>{items.length ? "Add missing items" : "Build the checklist"}</Button> : undefined} />
      <CardBody className="space-y-4">
        {items.length === 0 ? <p className="text-sm text-fg-muted">No checklist yet.</p> : null}
        {stages.map((stage) => {
          const rows = items.filter((item) => item.stage === stage);
          if (!rows.length) return null;
          return (
            <div key={stage}>
              <h3 className="mb-1 text-xs font-medium tracking-wide text-fg-muted uppercase">{stage}</h3>
              <ul className="divide-y divide-line-subtle">
                {rows.map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5 text-sm">
                    <span className="min-w-0 flex-1">{item.label} {item.required ? <Badge tone="warning">Required</Badge> : null} {item.overdue ? <Badge tone="danger">Overdue</Badge> : null}
                      <span className="block text-xs text-fg-muted">{[item.group, item.owner?.name, item.due_date ? `due ${formatDay(item.due_date)}` : null].filter(Boolean).join(" · ")}</span>
                    </span>
                    {canEdit ? (
                      <Select aria-label={`Status of ${item.label}`} value={item.status} onChange={(event) => run(() => changeEventChecklistItem(eventId, item.id, { status: event.target.value as "done" }))} className="w-44">
                        {Object.entries(ITEM_STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </Select>
                    ) : <Badge>{ITEM_STATUS_LABELS[item.status] ?? item.status}</Badge>}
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
