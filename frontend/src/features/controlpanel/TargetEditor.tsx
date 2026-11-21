import { useState } from "react";

import { useControlSetChannelTarget } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { Choice, problem, useRefreshPlan } from "./forms";

const PER = [{ value: "week", label: "per week" }, { value: "fortnight", label: "per fortnight" }, { value: "month", label: "per month" }, { value: "quarter", label: "per quarter" }, { value: "year", label: "per year" }, { value: "once", label: "once (no repeat)" }];

type Props = { channelId: string; label?: string | null; count?: number | null; per?: string | null; canEdit: boolean; onSaved?: () => void };

/** A channel's Target output: how many pieces per week, fortnight or month (any number), or once. The owner, Raghav and admins may change it. */
export function TargetEditor({ channelId, label, count, per, canEdit, onSaved }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2">
      {label ? <span className="text-fg">{label}</span> : <span className="text-fg-subtle">Not set</span>}
      {canEdit ? <button type="button" className="text-xs text-accent hover:underline" onClick={() => setOpen(true)}>{label ? "Change" : "Set target"}</button> : null}
      {open ? <TargetDialog channelId={channelId} count={count} per={per} onClose={() => setOpen(false)} onSaved={onSaved} /> : null}
    </span>
  );
}

function TargetDialog({ channelId, count, per, onClose, onSaved }: Omit<Props, "label" | "canEdit"> & { onClose: () => void }) {
  const [n, setN] = useState(count ? String(count) : "1");
  const [p, setP] = useState(per ?? "week");
  const [error, setError] = useState<string | null>(null);
  const set = useControlSetChannelTarget();
  const refresh = useRefreshPlan();
  const send = (clear: boolean) =>
    set.mutate(
      { channelId, data: clear ? { count: null, per: null } : { count: p === "once" ? null : Math.round(Number(n)), per: p } },
      { onSuccess: () => { toast.success(clear ? "Target cleared" : "Target saved"); void refresh(); onSaved?.(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) },
    );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Target output" description="How many pieces this channel should make. The sequences on it follow this. Nothing is posted or sent from here."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button>{per ? <Button onClick={() => send(true)} loading={set.isPending}>Clear target</Button> : null}<Button variant="primary" loading={set.isPending} onClick={() => send(false)}>Save target</Button></>}>
      <div className="flex flex-col gap-3">
        {p === "once" ? null : <Field label="How many" hint="Any number, at most one a day."><Input type="number" min={1} value={n} onChange={(e) => setN(e.target.value)} /></Field>}
        <Field label="Per"><Choice label="Per" value={p} options={PER} onChange={setP} /></Field>
      </div>
    </Dialog>
  );
}
