import { useState } from "react";

import { toLocalInput, fromLocalInput } from "@/features/calls/callRules";
import type { TeamMember } from "@/shared/api/generated/model";
import { createTask } from "@/shared/api/legacyWork";
import { cn } from "@/shared/lib/cn";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { RecordPicker, type PickedRecord } from "./RecordPicker";
import { SNOOZES, snoozeTo, type Snooze } from "./taskDue";
import { useRefreshTasks } from "./useTaskActions";

interface Props {
  onClose: () => void;
  team: TeamMember[] | undefined;
  meId: string | undefined;
  /** Opened from a record: the task is about it. */
  record?: PickedRecord;
  morningHour?: number;
  /** A suggested title the rep can change. */
  initialTitle?: string;
}

const ABOUT: PickedRecord["type"][] = ["contact", "deal", "company", "event"];

/** A to-do for you or a teammate, on a prospect, deal, account or event, due when it should happen. */
export function NewTaskDialog({ onClose, team, meId, record: fixed, morningHour = 9, initialTitle = "" }: Props) {
  const refresh = useRefreshTasks();
  const [title, setTitle] = useState(initialTitle);
  const [record, setRecord] = useState<PickedRecord | null>(fixed ?? null);
  const [due, setDue] = useState(() => toLocalInput(snoozeTo("tomorrow", new Date(), morningHour)));
  const [priority, setPriority] = useState<"low" | "medium" | "high">("medium");
  const [assignee, setAssignee] = useState(meId ?? "");
  const [description, setDescription] = useState("");
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const problem = title.trim().length < 3 ? "Say what needs doing" : !record ? "Pick what it's about" : null;

  const save = async () => {
    setTried(true);
    if (problem || !record) return;
    setSaving(true);
    try {
      const dueAt = fromLocalInput(due);
      await createTask({
        entity_type: record.type,
        entity_id: record.id,
        title: title.trim(),
        priority,
        ...(description.trim() ? { description: description.trim() } : {}),
        ...(dueAt ? { due_at: dueAt } : {}),
        ...(assignee ? { assigned_to_id: assignee } : {}),
      });
      const who = assignee && assignee !== meId ? team?.find((person) => person.id === assignee)?.name : null;
      toast.success(who ? `Task added for ${who}` : "Task added");
      refresh();
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The task wasn't added");
    } finally {
      setSaving(false);
    }
  };

  const pickDue = (key: Snooze) => setDue(toLocalInput(snoozeTo(key, new Date(), morningHour)));
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !saving && onClose()}
      title="New task"
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            Add task
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Field label="What needs doing">
          <Input autoFocus value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Send the pricing deck" />
        </Field>
        {fixed ? null : (
          <Field label="About">
            <RecordPicker value={record} onChange={setRecord} invalid={tried && !record} types={ABOUT} placeholder="A prospect, deal, account or event" />
          </Field>
        )}
        <Field label="Due">
          <Input type="datetime-local" value={due} onChange={(event) => setDue(event.target.value)} />
        </Field>
        <div className="-mt-1 flex flex-wrap gap-1.5">
          {SNOOZES.map((snooze) => {
            const value = toLocalInput(snoozeTo(snooze.key, new Date(), morningHour));
            return (
              <button
                key={snooze.key}
                type="button"
                onClick={() => pickDue(snooze.key)}
                className={cn("h-6 rounded-full border px-2 text-xs", due === value ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg")}
              >
                {snooze.label}
              </button>
            );
          })}
          <button type="button" onClick={() => setDue("")} className={cn("h-6 rounded-full border px-2 text-xs", !due ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg")}>
            No date
          </button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="For">
            <Select value={assignee} onChange={(event) => setAssignee(event.target.value)}>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.id === meId ? `${person.name} (you)` : person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Priority">
            <Select value={priority} onChange={(event) => setPriority(event.target.value as typeof priority)}>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </Select>
          </Field>
        </div>
        <Field label="Details (optional)">
          <Textarea rows={3} value={description} onChange={(event) => setDescription(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
