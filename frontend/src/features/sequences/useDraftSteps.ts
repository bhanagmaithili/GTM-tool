import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { SequenceDetail, Step } from "@/shared/api/generated/model";
import { getGetSequenceDetailQueryKey, saveSequenceDraft } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";
import { KIND_LABEL, problemsOf, toSaved, type DraftStep } from "./stepCopy";

const SAVE_AFTER = 700;
const HISTORY = 30;

export type SaveState = "saved" | "saving" | "unsaved" | "failed";

const fromServer = (steps: Step[]): DraftStep[] =>
  steps.map(({ id, number: _number, summary: _summary, problems: _problems, ...step }) => ({ ...step, key: id }));

/**
 * The steps on screen. A draft is edited here and saved on its own a moment after each change; a live version
 * without a draft is read-only. Adding, moving and deleting can be undone (the toast, or Cmd/Ctrl+Z).
 */
export function useDraftSteps(detail: SequenceDetail) {
  const queryClient = useQueryClient();
  const editing = detail.can_edit && Array.isArray(detail.draft_steps);
  const source = editing ? (detail.draft_steps ?? []) : detail.steps;
  // A new draft, a discard or a publish starts over from the server; our own saves don't.
  const resetKey = `${detail.id}:${editing}:${detail.version ?? 0}`;
  const [shown, setShown] = useState({ resetKey, steps: fromServer(source) });
  const [state, setState] = useState<SaveState>("saved");
  const history = useRef<DraftStep[][]>([]);
  const timer = useRef<number | undefined>(undefined);
  const pending = useRef(false);
  const edits = useRef(0);
  const inFlight = useRef<Promise<void> | null>(null);

  let steps = shown.steps;
  if (shown.resetKey !== resetKey) {
    steps = fromServer(source);
    setShown({ resetKey, steps });
    history.current = [];
  }
  const live = editing ? steps : fromServer(detail.steps);
  const latest = useRef(live);
  latest.current = live;

  const save = useCallback(async () => {
    window.clearTimeout(timer.current);
    while (inFlight.current) await inFlight.current;
    pending.current = false;
    const edit = edits.current;
    setState("saving");
    const request = saveSequenceDraft(detail.id, { steps: latest.current.map(toSaved) })
      .then((saved) => {
        queryClient.setQueryData(getGetSequenceDetailQueryKey(detail.id), saved);
        setState(edit === edits.current ? "saved" : "unsaved");
      })
      .catch((error: unknown) => {
        setState("failed");
        toast.error(isApiError(error) ? error.message : "Your changes didn't save. Check your connection; they'll save on the next edit.");
      })
      .finally(() => {
        inFlight.current = null;
      });
    inFlight.current = request;
    await request;
  }, [detail.id, queryClient]);

  // Leaving the page saves whatever is waiting.
  useEffect(
    () => () => {
      if (pending.current) void save();
    },
    [save],
  );

  const change = useCallback(
    (next: DraftStep[], structural = false) => {
      if (!editing) return;
      if (structural) history.current = [...history.current.slice(-HISTORY + 1), latest.current];
      edits.current += 1;
      pending.current = true;
      setShown((current) => ({ ...current, steps: next }));
      setState("unsaved");
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void save(), SAVE_AFTER);
    },
    [editing, save],
  );

  const undo = useCallback(() => {
    const previous = history.current.pop();
    if (previous) change(previous);
    return Boolean(previous);
  }, [change]);

  const actions = useMemo(
    () => ({
      update: (key: string, patch: Partial<DraftStep>) => change(latest.current.map((s) => (s.key === key ? { ...s, ...patch } : s))),
      insert: (index: number, step: DraftStep) => change([...latest.current.slice(0, index), step, ...latest.current.slice(index)], true),
      duplicate: (key: string) => {
        const index = latest.current.findIndex((s) => s.key === key);
        if (index >= 0) change([...latest.current.slice(0, index + 1), { ...latest.current[index], key: `${key}-copy-${Date.now()}` }, ...latest.current.slice(index + 1)], true);
      },
      move: (key: string, by: -1 | 1) => {
        const index = latest.current.findIndex((s) => s.key === key);
        const to = index + by;
        if (index < 0 || to < 0 || to >= latest.current.length) return;
        const next = [...latest.current];
        [next[index], next[to]] = [next[to], next[index]];
        change(next, true);
        toast.success(`Moved ${KIND_LABEL[next[to].kind] ?? "the step"} to step ${to + 1}`, { description: "Day numbers updated.", action: { label: "Undo", onClick: undo } });
      },
      remove: (key: string) => {
        const index = latest.current.findIndex((s) => s.key === key);
        if (index < 0) return;
        change(latest.current.filter((s) => s.key !== key), true);
        toast.success(`Step ${index + 1} deleted`, { action: { label: "Undo", onClick: undo } });
      },
    }),
    [change, undo],
  );

  /** Save anything waiting now, e.g. before publishing. */
  const flush = useCallback(async () => {
    if (pending.current || state === "failed") await save();
    else while (inFlight.current) await inFlight.current;
  }, [save, state]);

  return { steps: live, editing, problems: problemsOf(live), state, flush, undo, ...actions };
}

export type DraftSteps = ReturnType<typeof useDraftSteps>;
