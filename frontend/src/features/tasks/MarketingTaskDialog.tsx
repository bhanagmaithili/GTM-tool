import { useState } from "react";

import { toLocalInput, fromLocalInput } from "@/features/calls/callRules";
import { useCreateMarketingTask, useGetApprovalSettings, useListPrograms } from "@/shared/api/generated/tasks/tasks";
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
  const [channel, setChannel] = useState("");
  // Until the person picks, the approver is the Setting's default (an admin chooses it; Raghav until then).
  const defaultApprover = useGetApprovalSettings({ query: { staleTime: 60_000 } }).data?.default_approver?.id ?? "";
  const [picked, setApprover] = useState<string | null>(null);
  const approver = picked ?? defaultApprover;
  const [doneWhen, setDoneWhen] = useState("");
  const [repeats, setRepeats] = useState<"" | "weekly" | "monthly">("");
  const [due, setDue] = useState(() => toLocalInput(snoozeTo("tomorrow", new Date(), morningHour)));
  const [assignee, setAssignee] = useState(meId ?? "");
  const [description, setDescription] = useState("");
  const [tried, setTried] = useState(false);
  const channels = programs.find((option) => option.value === program)?.channels ?? [];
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
          ...(program && channel ? { channel } : {}),
          ...(approver ? { approver_id: approver } : {}),
          ...(doneWhen.trim() ? { done_when: doneWhen.trim() } : {}),
          ...(repeats ? { recurrence: repeats } : {}),
          ...(account && (account.type === "event" || account.type === "company") ? { link_type: account.type, link_id: account.id } : {}),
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
        <div className="flex flex-col gap-3">
          <Field label="Program (optional)">
            <Select
              disabled={!programs.length}
              value={program}
              onChange={(event) => {
                setProgram(event.target.value);
                setChannel("");
              }}
            >
              <option value="">No program</option>
              {programs.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          {!programs.length ? <p className="-mt-1 text-xs text-fg-muted">No programs yet: an admin adds them in Settings &gt; Fields &amp; options &gt; Marketing programs.</p> : null}
          <Field label="Channel (optional)">
            <Select disabled={!channels.length} value={channel} onChange={(event) => setChannel(event.target.value)}>
              <option value="">{program && !channels.length ? "This program has no channels" : "No channel"}</option>
              {channels.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="About an event or an account (optional)">
          <RecordPicker value={account} onChange={setAccount} types={["event", "company"]} placeholder="An event or an account, or leave empty" />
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
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Approved by (optional)">
            <Select value={approver} onChange={(event) => setApprover(event.target.value)}>
              <option value="">Nobody</option>
              {team?.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Repeats">
            <Select value={repeats} onChange={(event) => setRepeats(event.target.value as typeof repeats)}>
              <option value="">Doesn't repeat</option>
              <option value="weekly">Every week</option>
              <option value="monthly">Every month</option>
            </Select>
          </Field>
        </div>
        <Field label="Done when (optional)">
          <Input value={doneWhen} onChange={(event) => setDoneWhen(event.target.value)} placeholder="The page is live and indexed" />
        </Field>
        <Field label="Details (optional)">
          <Textarea rows={3} value={description} onChange={(event) => setDescription(event.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
