import { useSearchParams } from "react-router-dom";

import type { GetTaskQueueParams } from "@/shared/api/generated/model";
import type { DueBucket } from "./taskDue";

export type Scope = "mine" | "delegated" | "team";
export type Kind = "" | "task" | "sequence";
export type Entity = "" | "contact" | "deal" | "company" | "event";

export interface TaskListState {
  scope: Scope;
  status: "open" | "done";
  kind: Kind;
  entity: Entity;
  q: string;
  due: DueBucket | "";
  assignee: string;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
/** A person in a link must be a user id: a name or an email there would make the queue answer 422 and the whole list read "Tasks didn't load". */
const personId = (value: string | null): string => (value && UUID.test(value) ? value : "");

const oneOf = <T extends string>(value: string | null, allowed: readonly T[], fallback: T): T => (allowed.includes(value as T) ? (value as T) : fallback);

/** The Tasks page's view and filters, kept in the URL so a link opens the same list. */
export function useTaskListState() {
  const [params, setParams] = useSearchParams();
  const state: TaskListState = {
    scope: oneOf(params.get("scope"), ["mine", "delegated", "team"] as const, "mine"),
    status: oneOf(params.get("status"), ["open", "done"] as const, "open"),
    kind: oneOf(params.get("kind"), ["", "task", "sequence"] as const, ""),
    entity: oneOf(params.get("entity"), ["", "contact", "deal", "company", "event"] as const, ""),
    q: params.get("q") ?? "",
    due: oneOf(params.get("due"), ["", "overdue", "today", "tomorrow", "week", "later", "none"] as const, ""),
    assignee: personId(params.get("assignee")),
  };
  const update = (patch: Partial<TaskListState>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(patch)) {
          if (value) next.set(key, String(value));
          else next.delete(key);
        }
        if (patch.scope && patch.scope !== "team") next.delete("assignee");
        return next;
      },
      { replace: true },
    );
  const query = (tz: string): GetTaskQueueParams => ({
    scope: state.scope,
    status: state.status,
    tz,
    ...(state.kind ? { kind: state.kind } : {}),
    ...(state.entity ? { entity_type: state.entity } : {}),
    ...(state.q.trim() ? { q: state.q.trim() } : {}),
    ...(state.scope === "team" && state.assignee ? { assignee: state.assignee } : {}),
  });
  const setParam = (key: string, value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  return {
    state,
    update,
    query,
    newTask: params.get("new") === "task",
    setNewTask: (open: boolean) => setParam("new", open ? "task" : null),
    // The open task is in the URL too, so a link to it opens it.
    openTask: params.get("task"),
    setOpenTask: (id: string | null) => setParam("task", id),
  };
}
