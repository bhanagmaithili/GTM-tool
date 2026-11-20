import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import type { TaskActions } from "@/features/tasks/useTaskActions";
import { apiFetch } from "@/shared/api/http";
import { Button, Field, Textarea } from "@/shared/ui";

export interface DecisionView {
  is_decision: boolean;
  question: string | null;
  options: string[];
  place_url: string | null;
  place_label: string | null;
  decided: { option: string; note: string | null; by_name: string | null; at: string } | null;
}

export const CLOSE_ANYWAY = "No decision recorded. Close anyway?";
const url = (taskId: string) => `/api/v2/marketing/my-day/tasks/${taskId}/decision`;
const key = (taskId: string) => ["marketing", "decision", taskId] as const;
export const fetchDecision = (taskId: string) => apiFetch<DecisionView>(url(taskId));

/** Mark done on a decision task with no decision recorded asks first. Wraps the shared task actions; every other action is the shared one. */
export function withDecisionGuard(actions: TaskActions, confirm: (text: string) => boolean = (text) => window.confirm(text)): TaskActions {
  return {
    ...actions,
    complete: async (id: string) => {
      const view = await fetchDecision(id).catch(() => null);
      if (view?.is_decision && !view.decided && !confirm(CLOSE_ANYWAY)) return false;
      return actions.complete(id);
    },
  };
}

/** The Decide block of the Marketing task drawer: the question's options as radio rows, a note, Record decision, and a link to where the decision belongs. Nothing for a task that is not a decision. */
export function DecideBlock({ taskId }: { taskId: string }) {
  const client = useQueryClient();
  const { data } = useQuery({ queryKey: key(taskId), queryFn: () => fetchDecision(taskId), staleTime: 30_000 });
  const [option, setOption] = useState("");
  const [note, setNote] = useState("");
  const record = useMutation({
    mutationFn: () => apiFetch<DecisionView>(url(taskId), { method: "POST", body: JSON.stringify({ option, note: note.trim() || null }) }),
    onSuccess: (view) => {
      client.setQueryData(key(taskId), view);
      void client.invalidateQueries({ queryKey: ["marketing", "my-day"] });
      toast.success("Decision recorded");
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "That didn't work"),
  });
  if (!data?.is_decision) return null;
  return (
    <section aria-label="Your decision" className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <h3 className="text-xs font-medium text-fg-muted">Your decision</h3>
      {data.question ? <p className="font-medium">{data.question}</p> : null}
      {data.decided ? (
        <p>
          Decided: <span className="font-medium">{data.decided.option}</span>
          {data.decided.note ? ` · ${data.decided.note}` : ""}
          {data.decided.by_name ? ` (${data.decided.by_name})` : ""}
        </p>
      ) : data.options.length ? (
        <>
          <div role="radiogroup" aria-label="Options" className="flex flex-col gap-1.5">
            {data.options.map((choice) => (
              <label key={choice} className="flex items-start gap-2 rounded-md border border-line px-2.5 py-2">
                <input type="radio" name={`decision-${taskId}`} checked={option === choice} onChange={() => setOption(choice)} className="mt-0.5" />
                <span>{choice}</span>
              </label>
            ))}
          </div>
          <Field label="Note">
            <Textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} placeholder="Why, or what to watch for" />
          </Field>
          <div className="flex justify-end">
            <Button variant="primary" size="sm" disabled={!option || record.isPending} onClick={() => record.mutate()}>
              Record decision
            </Button>
          </div>
        </>
      ) : (
        <p className="text-fg-muted">No decision is recorded on this task. Mark done closes it without one.</p>
      )}
      {data.place_url ? (
        <Link to={data.place_url} className="text-sm text-accent hover:underline">
          {data.place_label ? `Open ${data.place_label}` : "Open where this belongs"}
        </Link>
      ) : null}
    </section>
  );
}
