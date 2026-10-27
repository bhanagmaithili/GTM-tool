import { AlarmClock, Check, Trash2, UserRoundPlus, X } from "lucide-react";
import { useState } from "react";

import type { TaskItem, TeamMember } from "@/shared/api/generated/model";
import { deleteTask, setTaskStatus, updateTask } from "@/shared/api/legacyWork";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, toast } from "@/shared/ui";
import { SNOOZES, snoozeTo } from "./taskDue";
import { useRefreshTasks } from "./useTaskActions";

interface Props {
  selected: TaskItem[];
  team: TeamMember[] | undefined;
  onClear: () => void;
  morningHour: number;
}

/** Clear, push back, hand over or delete several tasks at once. Tasks you can't change are left alone. */
export function TaskBulkBar({ selected, team, onClear, morningHour }: Props) {
  const refresh = useRefreshTasks();
  const [busy, setBusy] = useState(false);
  if (!selected.length) return null;
  const manageable = selected.filter((task) => task.can_manage && task.status === "open");
  // Sequence steps complete by logging their touch, so bulk "done" leaves them out.
  const completable = manageable.filter((task) => task.kind !== "sequence");
  const deletable = selected.filter((task) => task.can_delete);

  const run = async (tasks: TaskItem[], action: (task: TaskItem) => Promise<unknown>, done: (count: number) => string) => {
    setBusy(true);
    const results = await Promise.allSettled(tasks.map(action));
    const ok = results.filter((result) => result.status === "fulfilled").length;
    setBusy(false);
    refresh();
    onClear();
    const skipped = selected.length - ok;
    toast.success(done(ok), skipped ? { description: `${skipped} left as they were: not yours to change, or a sequence step.` } : undefined);
  };

  return (
    <div
      data-ui=""
      role="toolbar"
      aria-label="Bulk actions"
      className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 pl-3 font-ui text-sm text-fg shadow-pop"
    >
      <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{selected.length} selected</span>
      <Button size="sm" disabled={!completable.length || busy} onClick={() => void run(completable, (t) => setTaskStatus(t.id, "completed"), (n) => `${n} done`)}>
        <Check /> Done
      </Button>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" disabled={!manageable.length || busy}>
            <AlarmClock /> Snooze
          </Button>
        </MenuTrigger>
        <MenuContent side="top">
          {SNOOZES.map((snooze) => (
            <MenuItem key={snooze.key} onSelect={() => void run(manageable, (t) => updateTask(t.id, { due_at: snoozeTo(snooze.key, new Date(), morningHour).toISOString() }), (n) => `${n} moved`)}>
              {snooze.label}
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" disabled={!manageable.length || busy}>
            <UserRoundPlus /> Hand over
          </Button>
        </MenuTrigger>
        <MenuContent side="top" className="max-h-72 overflow-y-auto">
          <MenuLabel>Give them to</MenuLabel>
          {team?.map((person) => (
            <MenuItem key={person.id} onSelect={() => void run(manageable, (t) => updateTask(t.id, { assigned_to_id: person.id }), (n) => `${n} handed to ${person.name}`)}>
              {person.name}
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
      <Button
        size="sm"
        disabled={!deletable.length || busy}
        onClick={() => window.confirm(`Delete ${deletable.length} task${deletable.length === 1 ? "" : "s"}?`) && void run(deletable, (t) => deleteTask(t.id), (n) => `${n} deleted`)}
      >
        <Trash2 /> Delete
      </Button>
      <Button size="icon" variant="ghost" aria-label="Clear selection" onClick={onClear}>
        <X />
      </Button>
    </div>
  );
}
