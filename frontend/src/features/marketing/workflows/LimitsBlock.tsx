import { useEffect, useRef, useState } from "react";

import { getWorkflowLimitsQueryKey, useWorkflowLimits, useWorkflowResetLimit, useWorkflowSaveLimit } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import { ApiError } from "@/shared/api/http";
import { Button, Input, Skeleton, toast } from "@/shared/ui";
import { useQueryClient } from "@tanstack/react-query";
import { limitProblem } from "./limitsCheck";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be saved. Try again.");

/** The Limits block under an editable content type: the shortest and longest body (in characters) that shows no warning. Warnings first: a length outside the limits shows a warning on the piece and never blocks. Saved in the one settings value the reader uses; Reset to default removes the override. Marketing admins only (the route answers 403 to anyone else, and then the block is not drawn). */
export function LimitsBlock({ typeKey }: { typeKey: string }) {
  const query = useWorkflowLimits();
  const queryClient = useQueryClient();
  const row = query.data?.find((r) => r.type_key === typeKey);
  const [low, setLow] = useState("");
  const [high, setHigh] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (row) { setLow(String(row.min)); setHigh(String(row.max)); setError(null); } }, [row?.min, row?.max, row?.type_key]); // eslint-disable-line react-hooks/exhaustive-deps
  const saved = useRef<string | number | undefined>(undefined);
  const clearSaved = () => { if (saved.current !== undefined) { toast.dismiss(saved.current); saved.current = undefined; } }; // an old "saved" note never stays beside a new edit or an error
  const edit = (set: (v: string) => void) => (e: React.ChangeEvent<HTMLInputElement>) => { clearSaved(); set(e.target.value); };
  const done = (message: string) => ({ onSuccess: () => { clearSaved(); setError(null); saved.current = toast.success(message); void queryClient.invalidateQueries({ queryKey: getWorkflowLimitsQueryKey() }); }, onError: (e: unknown) => { clearSaved(); setError(why(e)); } });
  const save = useWorkflowSaveLimit();
  const reset = useWorkflowResetLimit();
  if (query.isPending) return <Skeleton className="h-24 w-full" />;
  if (query.isError || !row) return null; // not a marketing admin (403) or not loaded: no block, nothing to change
  const problem = limitProblem(low, high);
  const unchanged = low.trim() === String(row.min) && high.trim() === String(row.max);
  const busy = save.isPending || reset.isPending;
  return (
    <section className="flex flex-col gap-2 border-t border-line-subtle pt-3" aria-label={`Limits for ${row.label}`}>
      <h3 className="text-xs font-semibold">Limits</h3>
      <p className="text-xs text-fg-muted">A length outside these limits shows a warning on the piece; it does not block.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs">Minimum (characters)<Input aria-label="Minimum (characters)" inputMode="numeric" className="w-36" value={low} onChange={edit(setLow)} /></label>
        <label className="flex flex-col gap-1 text-xs">Maximum (characters)<Input aria-label="Maximum (characters)" inputMode="numeric" className="w-36" value={high} onChange={edit(setHigh)} /></label>
        <Button size="sm" disabled={busy || unchanged || problem !== null} onClick={() => save.mutate({ typeKey, data: { min: Number(low), max: Number(high) } }, done("Limits saved. Nothing was sent."))}>Save limits</Button>
        <Button size="sm" variant="secondary" disabled={busy || !row.overridden} onClick={() => reset.mutate({ typeKey }, done("Back to the default limits."))}>Reset to default</Button>
      </div>
      <p className="text-xs text-fg-subtle">Default: {row.default_min.toLocaleString("en-US")} to {row.default_max.toLocaleString("en-US")} characters.{row.overridden ? " Changed from the default." : ""}</p>
      {!unchanged && problem ? <p role="alert" className="text-xs text-danger">{problem}</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
