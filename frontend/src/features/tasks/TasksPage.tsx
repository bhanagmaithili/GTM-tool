import { keepPreviousData } from "@tanstack/react-query";
import { ListChecks, Plus } from "lucide-react";
import { useMemo, useState } from "react";

import { MyDeliverablesDue } from "@/features/events/MyDeliverablesDue";
import { useGetTaskQueue } from "@/shared/api/generated/tasks/tasks";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import type { TaskItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { useNow } from "@/shared/lib/useNow";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { usePageWorkspace } from "@/shared/session/workspace";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, SearchInput, Segmented, Select, Skeleton } from "@/shared/ui";
import { ApprovalPanel } from "./ApprovalPanel";
import { MarketingTaskDialog } from "./MarketingTaskDialog";
import { NewTaskDialog } from "./NewTaskDialog";
import { TaskBulkBar } from "./TaskBulkBar";
import { TaskDetailSheet } from "./TaskDetailSheet";
import { BUCKETS, bucketOf, type DueBucket } from "./taskDue";
import { TaskRow } from "./TaskRow";
import { TaskWork } from "./TaskWork";
import { useTaskActions } from "./useTaskActions";
import { useTaskListState, type Entity, type Kind } from "./useTaskListState";
import { useTaskWork } from "./useTaskWork";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const FIVE_MINUTES = 5 * 60_000;
const DONE_PAGE = 100;
// The most closed tasks the queue sends at once; asking for more answers 422.
const DONE_MAX = 500;

/** Every to-do in one list, soonest first, cleared in place: tick it, snooze it, hand it over, or do the step. */
export function TasksPage() {
  const now = useNow();
  const pageWorkspace = usePageWorkspace();
  const marketing = pageWorkspace === "marketing";
  const { data: me } = useMe();
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const { state, update, query, newTask, setNewTask, openTask, setOpenTask } = useTaskListState();
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const [limit, setLimit] = useState(DONE_PAGE);
  const queue = useGetTaskQueue({ ...query(TZ), ...(state.status === "done" ? { limit } : {}) }, { query: { placeholderData: keepPreviousData } });
  const actions = useTaskActions();
  const work = useTaskWork();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [draft, setDraft] = useSearchDraft(state.q, (q) => update({ q }));

  const items = useMemo(() => queue.data?.items ?? [], [queue.data]);
  const shown = state.status === "open" && state.due ? items.filter((task) => bucketOf(task.due_at, now) === state.due) : items;
  const groups = state.status === "open" ? BUCKETS.map((b) => ({ ...b, tasks: shown.filter((task) => bucketOf(task.due_at, now) === b.key) })).filter((g) => g.tasks.length) : [{ key: "done", label: "Done", tasks: shown }];
  const c = queue.data?.counts;
  // Open tasks all come back, so the buckets count exactly what the filters show.
  const perBucket = new Map<DueBucket, number>();
  if (state.status === "open") for (const task of items) perBucket.set(bucketOf(task.due_at, now), (perBucket.get(bucketOf(task.due_at, now)) ?? 0) + 1);
  const chosen = items.filter((task) => selected.has(task.id));
  const toggle = (id: string, on: boolean) =>
    setSelected((current) => {
      const next = new Set(current);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const chip = (key: DueBucket, label: string, count: number, tone?: string) => (
    <button
      key={key}
      type="button"
      onClick={() => update({ due: state.due === key ? "" : key })}
      aria-pressed={state.due === key}
      className={cn("inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-sm", state.due === key ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg")}
    >
      {label} <span className={cn("font-semibold tabular-nums", tone)}>{count ?? "–"}</span>
    </button>
  );
  const row = (task: TaskItem) => (
    <TaskRow
      key={task.id}
      task={task}
      now={now}
      actions={actions}
      morningHour={morningHour}
      onOpen={(t) => setOpenTask(t.id)}
      onCall={work.callTask}
      onTouch={work.touchTask}
      showAssignee={state.scope !== "mine"}
      selection={{ selected: selected.has(task.id), onChange: (on) => toggle(task.id, on) }}
    />
  );

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ListChecks />
          </IconMark>
        }
        title="Tasks"
        meta={c ? `${c.open} open` : undefined}
        actions={
          <>
            <Segmented
              label="Whose tasks"
              value={state.scope}
              onChange={(scope) => update({ scope })}
              options={[
                { value: "mine", label: "Mine" },
                { value: "delegated", label: "I gave others" },
                { value: "team", label: "Team" },
              ]}
            />
            <Button size="sm" variant="primary" onClick={() => setNewTask(true)}>
              <Plus /> New task
            </Button>
          </>
        }
      />
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5 md:px-6">
        <SearchInput value={draft} onChange={setDraft} placeholder="Search tasks or who they're about" aria-label="Search tasks" className="w-72 max-sm:w-full" />
        <Select aria-label="Kind" value={state.kind} onChange={(e) => update({ kind: e.target.value as Kind })} className="h-8 w-auto">
          <option value="">All work</option>
          <option value="task">Tasks</option>
          <option value="sequence">Sequence steps</option>
        </Select>
        <Select aria-label="About" value={state.entity} onChange={(e) => update({ entity: e.target.value as Entity })} className="h-8 w-auto">
          <option value="">Any record</option>
          <option value="contact">Prospects</option>
          <option value="deal">Deals</option>
          <option value="company">Accounts</option>
          {marketing ? <option value="event">Events</option> : null}
        </Select>
        {state.scope === "team" ? (
          <Select aria-label="Assignee" value={state.assignee} onChange={(e) => update({ assignee: e.target.value })} className="h-8 w-auto">
            <option value="">Everyone</option>
            {team?.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </Select>
        ) : null}
        <span className="flex-1" />
        <Segmented label="Status" value={state.status} onChange={(status) => update({ status, due: "" })} options={[{ value: "open", label: "To do" }, { value: "done", label: `Done${c ? ` · ${c.done}` : ""}` }]} />
      </div>
      {marketing ? <ApprovalPanel onOpen={setOpenTask} /> : null}
      {state.status === "open" ? (
        <div className="flex flex-wrap gap-2 px-4 pt-3 md:px-6">
          {BUCKETS.filter((b) => b.key === "overdue" || b.key === "today" || perBucket.get(b.key)).map((b) =>
            chip(b.key, b.label, perBucket.get(b.key) ?? 0, b.key === "overdue" && perBucket.get("overdue") ? "text-danger" : undefined),
          )}
        </div>
      ) : null}
      <div className="flex flex-col gap-5 px-4 py-4 md:px-6">
        {state.scope === "mine" && state.status === "open" && (pageWorkspace === "sales" || pageWorkspace === "marketing") ? <MyDeliverablesDue workspace={pageWorkspace} /> : null}
        {queue.isLoading ? (
          <Skeleton className="h-64" />
        ) : queue.error ? (
          <ErrorState title="Tasks didn't load" action={<Button onClick={() => void queue.refetch()}>Retry</Button>} />
        ) : !shown.length ? (
          <EmptyState
            title={state.status === "done" ? "Nothing done yet" : state.q || state.kind || state.entity || state.due ? "No tasks match" : "You're all caught up"}
            description={state.status === "open" && !state.q ? "New tasks, sequence steps and suggestions land here as they come due." : undefined}
            action={state.status === "open" ? <Button onClick={() => setNewTask(true)}>New task</Button> : undefined}
          />
        ) : (
          groups.map((group) => (
            <section key={group.key} aria-label={group.label}>
              <h2 className={cn("mb-1.5 flex items-center gap-2 text-xs font-medium", group.key === "overdue" ? "text-danger" : "text-fg-muted")}>
                {group.label} <span className="tabular-nums">{group.tasks.length}</span>
              </h2>
              <ul className="divide-y divide-line-subtle rounded-lg border border-line">{group.tasks.map(row)}</ul>
            </section>
          ))
        )}
        {state.status === "done" && c && items.length < c.done ? (
          limit < DONE_MAX ? (
            <Button variant="ghost" className="self-center" onClick={() => setLimit(Math.min(limit + DONE_PAGE, DONE_MAX))}>
              Show older ({c.done - items.length} more)
            </Button>
          ) : (
            <p className="self-center text-sm text-fg-muted">Showing the latest {DONE_MAX}. Search to find older ones.</p>
          )
        ) : null}
      </div>
      <TaskBulkBar selected={chosen} team={team} onClear={() => setSelected(new Set())} morningHour={morningHour} />
      {openTask ? (
        <TaskDetailSheet taskId={openTask} team={team} actions={actions} onClose={() => setOpenTask(null)} onCall={work.callTask} onTouch={work.touchTask} morningHour={morningHour} />
      ) : null}
      {newTask ? (
        marketing ? <MarketingTaskDialog team={team} meId={me?.id} morningHour={morningHour} onClose={() => setNewTask(false)} /> : <NewTaskDialog team={team} meId={me?.id} morningHour={morningHour} onClose={() => setNewTask(false)} />
      ) : null}
      <TaskWork work={work} />
    </Page>
  );
}

export default TasksPage;
