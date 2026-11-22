import { useEffect, useRef, useState } from "react";

import { getWorkflowSpendCapQueryKey, useWorkflowResetSpendCap, useWorkflowSaveSpendCap, useWorkflowSpendCap } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import { ApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Input, Skeleton, toast } from "@/shared/ui";
import { useQueryClient } from "@tanstack/react-query";
import { capProblem } from "./spendCapCheck";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be saved. Try again.");
const usd = (n: number) => `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** The new-flow agent spend cap, next to the content Limits: how many US dollars of REAL agent runs a day the new-flow channels may start. 0 (the default) means no real agent call is allowed; the in-CRM test agent is never counted. Enforced on the server before every call to Studio; a refused step shows "Needs attention". Marketing admins only (the route answers 403 to anyone else, and then the row is not drawn). */
export function SpendCapRow() {
  const query = useWorkflowSpendCap();
  const { data: me } = useMe();
  const isCeo = me?.role === "ceo"; // the same source as the New-flow switch: a cap above 0 lets a real agent run, so only the CEO sets one
  const queryClient = useQueryClient();
  const row = query.data;
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (row) { setText(String(row.cap_usd)); setError(null); } }, [row?.cap_usd]); // eslint-disable-line react-hooks/exhaustive-deps
  const saved = useRef<string | number | undefined>(undefined);
  const clearSaved = () => { if (saved.current !== undefined) { toast.dismiss(saved.current); saved.current = undefined; } }; // an old "saved" note never stays beside a new edit or an error
  const done = (message: string) => ({ onSuccess: () => { clearSaved(); setError(null); saved.current = toast.success(message); void queryClient.invalidateQueries({ queryKey: getWorkflowSpendCapQueryKey() }); }, onError: (e: unknown) => { clearSaved(); setError(why(e)); } });
  const save = useWorkflowSaveSpendCap();
  const reset = useWorkflowResetSpendCap();
  if (query.isPending) return <Skeleton className="h-20 w-full" />;
  if (query.isError || !row) return null; // not a marketing admin (403) or not loaded: no row, nothing to change
  const problem = capProblem(text);
  const unchanged = text.trim() !== "" && Number(text.trim()) === row.cap_usd;
  const busy = save.isPending || reset.isPending;
  const needsCeo = !isCeo && problem === null && Number(text.trim()) > 0;
  return (
    <section className="flex flex-col gap-2 border-t border-line-subtle pt-3" aria-label="New-flow agent spend cap">
      <h3 className="text-xs font-semibold">New-flow agent spend cap (USD per day)</h3>
      <p className="text-xs text-fg-muted">The most real agent runs from channels on the new flow may cost in one day (India time). 0 means no real agent call is allowed. The test agent is never counted. A run over the cap is not sent to Studio and shows "Needs attention".</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs">Daily cap (USD)<Input aria-label="Daily cap (USD)" inputMode="decimal" className="w-36" value={text} onChange={(e) => { clearSaved(); setText(e.target.value); }} /></label>
        <Button size="sm" disabled={busy || unchanged || problem !== null || needsCeo} onClick={() => save.mutate({ data: { cap_usd: Number(text.trim()) } }, done("Spend cap saved. Nothing was sent."))}>Save cap</Button>
        <Button size="sm" variant="secondary" disabled={busy || !row.overridden} onClick={() => reset.mutate(undefined, done("Back to the default cap (0)."))}>Reset to default</Button>
      </div>
      <p className="text-xs text-fg-subtle">Default: {usd(row.default_cap_usd)}. Counted today: {usd(row.counted_today_usd)}, each run without a dollar figure from Studio counted at about {usd(row.estimate_usd)}.{row.overridden ? " Changed from the default." : ""}</p>
      {needsCeo ? <p className="text-xs text-fg-muted">Only the CEO can allow real agent spend. You can set the cap to 0 or reset it.</p> : null}
      {!unchanged && problem ? <p role="alert" className="text-xs text-danger">{problem}</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
