import { useState } from "react";

import { useControlSetVerdict } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanMotionHeader } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Field, Segmented, Textarea, toast } from "@/shared/ui";
import { problem, useRefreshPlan } from "./forms";
import { VerdictPill } from "./parts";

const OPTIONS = [{ value: "working", label: "Working" }, { value: "too_early", label: "Too early to call" }, { value: "not_working", label: "Not working yet" }];

/** The motion's verdict: a person picks one of three and must say why. Saving records who and when and writes the Review log. */
export function VerdictControl({ header }: { header: PlanMotionHeader }) {
  const [choice, setChoice] = useState<string>(header.verdict ?? "");
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const save = useControlSetVerdict();
  const submit = () => {
    if (!choice || !reason.trim()) { setError("Pick a verdict and say why."); return; }
    save.mutate({ key: header.key, data: { verdict: choice as "working", reason } }, {
      onSuccess: () => { setOpen(false); setReason(""); setError(null); toast.success("Verdict saved"); void refresh(); },
      onError: (e) => setError(problem(e, "The verdict didn't save. Try again.")),
    });
  };
  return (
    <div className="flex flex-col gap-1.5">
      <VerdictPill verdict={header.verdict} label={header.verdict_label} />
      {header.verdict_reason ? <p className="text-sm">{header.verdict_reason}</p> : null}
      <p className="text-xs text-fg-muted">{header.verdict_set_by && header.verdict_set_at ? `Set by ${header.verdict_set_by.name}, ${formatDateTime(header.verdict_set_at)}. ` : "No verdict set yet. "}Reviewed every Friday.</p>
      {header.verdict_due ? <p role="status" className="text-xs font-medium text-warning">{header.verdict ? "Not reviewed for over 7 days: set the verdict again, or confirm it, with a reason." : "No verdict yet: set one at the Friday review."}</p> : null}
      {open ? (
        <div className="flex flex-col gap-2">
          <Segmented fill label="Verdict" options={OPTIONS} value={choice} onChange={setChoice} />
          <Field label="Why" error={error ?? undefined}><Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="What you saw that makes it so" /></Field>
          <div className="flex gap-2">
            <Button variant="primary" size="sm" loading={save.isPending} onClick={submit}>Save verdict</Button>
            <Button size="sm" onClick={() => { setOpen(false); setError(null); }}>Cancel</Button>
          </div>
        </div>
      ) : <Button size="sm" className="self-start" onClick={() => { setChoice(header.verdict ?? ""); setOpen(true); }}>{header.verdict ? "Change verdict" : "Set verdict"}</Button>}
    </div>
  );
}
