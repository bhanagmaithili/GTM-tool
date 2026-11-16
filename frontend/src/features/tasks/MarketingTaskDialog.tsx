import { useState } from "react";

import { toLocalInput, fromLocalInput } from "@/features/calls/callRules";
import { useCreateMarketingTask, useListPrograms } from "@/shared/api/generated/tasks/tasks";
import type { TeamMember } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { RecordPicker, type PickedRecord } from "./RecordPicker";
import { snoozeTo } from "./taskDue";
import { useRefreshTasks } from "./useTaskActions";

interface Props {
  onClose: () => void;
  team: TeamMember[] | undefined;
  meId: string | undefined;
  morningHour?: number;
}

/** A Marketing task: not about a prospect or a deal. It may be about an account, filed under one of the team's programs, due when it should happen. */
export function MarketingTaskDialog({ onClose, team, meId, morningHour = 9 }: Props) {
  const refresh = useRefreshTasks();
  const programs = useListPrograms({ query: { staleTime: 60_000 } }).data ?? [];
  const create = useCreateMarketingTask();
  const [title, setTitle] = useState("");
  const [account, setAccount] = useState<PickedRecord | null>(null);
  const [program, setProgram] = useState("");
  const [due, setDue] = useState(() => toLocalInput(snoozeTo("tomorrow", new Date(), morningHour)));
  const [assignee, setAssignee] = useState(meId ?? "");
  const [description, setDescription] = useState("");
  const [tried, setTried] = useState(false);
  const problem = title.trim().length < 3 ? "Say what needs doing" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    const dueAt = fromLocalInput(due);
    try {
      await create.mutateAsync({
        data: {
          title: title.trim(),
          ...(description.trim() ? { description: description.trim() } : {}),
          ...(dueAt ? { due_at: dueAt } : {}),
          ...(assignee ? { assigned_to_id: assignee } : {}),
          ...(program ? { program } : {}),
          ...(account ? { link_type: "company" as const, link_id: account.id } : {}),
        },
      });
      toast.success("Task added");
      refresh();
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The task wasn't added");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="New task"
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => void save()}>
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
          <Input autoFocus value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Send the Encore artwork to the supplier" />
        </Field>
        {programs.length ? (
          <Field label="Program (optional)">
            <Select value={program} onChange={(event) => setProgram(event.target.value)}>
              <option value="">No program</option>
              {programs.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Field label="About an account (optional)">
          <RecordPicker value={account} onChange={setAccount} types={["company"]} placeholder="An account, or leave empty" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Due">
            <Input type="datetime-local" value={due} onChange={(event) => setDue(event.target.value)} />
          </Field>
          <Field label="For">
            <Select value={assignee} onChange={(event) => setAssignee(event.target.value)}>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.id === meId ? `${person.name} (you)` : person.name}
                </option>
              ))}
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
