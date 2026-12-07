import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Dialog, Select, Skeleton, Textarea } from "@/shared/ui";
import { PUSH_KINDS, type PushKind, type Reason, useMeCan, usePush, useWhy } from "./leadScoringApi";

const sign = (n: number) => (n > 0 ? `+${n}` : String(n));
const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.");

function Points({ title, rows, total }: { title: string; rows: Reason[]; total: number | null }) {
  return (
    <section aria-label={title} className="flex flex-col gap-1">
      <h3 className="flex justify-between text-sm font-semibold"><span>{title}</span><span>{total === null ? "Not enough data" : total}</span></h3>
      {rows.length ? (
        <ul className="flex flex-col gap-0.5 text-sm">
          {rows.map((r, i) => (
            <li key={`${r.label}-${i}`} className="flex justify-between gap-3"><span>{r.label}</span><span className={r.points < 0 ? "text-danger" : r.points ? "" : "text-fg-muted"}>{sign(r.points)}</span></li>
          ))}
        </ul>
      ) : <p className="text-xs text-fg-muted">Nothing counted yet.</p>}
    </section>
  );
}

/** "Why did this person get this score?": each contribution with its points, the history of changes, and Push to sales (a reason is needed; the score is not changed). */
export function WhyDialog({ leadId, onClose }: { leadId: string; onClose: () => void }) {
  const data = useWhy(leadId).data;
  const push = usePush(leadId);
  const canPush = useMeCan().data?.push;
  const [reason, setReason] = useState("");
  const [kind, setKind] = useState<PushKind>("engaging");
  const [error, setError] = useState<string | null>(null);
  const p = data?.person;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side="right" title={p ? `Why this score: ${p.name}` : "Why this score"}>
      {!data || !p ? <Skeleton className="h-40" /> : (
        <div className="flex flex-col gap-4">
          <p className="text-sm text-fg-muted">{[p.title, p.company].filter(Boolean).join(" at ")} · <strong className="text-fg">{p.band_label}</strong>{p.pushed ? " (pushed to sales)" : ""}</p>
          {p.disqualified_for ? <p role="status" className="rounded-md bg-surface-muted p-2 text-sm">Out of routing: {p.disqualified_for}</p> : null}
          <Points title="Profile (fit)" rows={data.profile} total={p.profile} />
          <Points title="Activity (intent)" rows={data.activity} total={p.activity} />
          <p className="flex justify-between text-sm font-semibold"><span>Combined</span><span>{p.combined ?? "Not enough data"}</span></p>
          {canPush && p.band !== "disqualified" && !p.pushed ? (
            <div className="flex flex-col gap-1 border-t border-line-subtle pt-3">
              <label className="flex flex-col gap-1 text-xs font-medium">Push to sales: the reason
                <Select value={kind} onChange={(e) => { setKind(e.target.value as PushKind); setError(null); }}>
                  {PUSH_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
                </Select>
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium">{kind === "other" ? "Say why" : "A line more (optional)"}
                <Textarea rows={2} value={reason} onChange={(e) => { setReason(e.target.value); setError(null); }} />
              </label>
              <Button size="sm" variant="secondary" disabled={kind === "other" && !reason.trim()} loading={push.isPending} onClick={() => push.mutate({ kind, reason }, { onError: (e) => setError(why(e)) })}>Push to sales</Button>
              {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
            </div>
          ) : p.pushed && data.push_reason ? <p className="border-t border-line-subtle pt-3 text-sm">Pushed to sales: {data.push_reason}</p> : null}
          <section aria-label="History" className="flex flex-col gap-1 border-t border-line-subtle pt-3">
            <h3 className="text-sm font-semibold">History</h3>
            <ul className="flex flex-col gap-0.5 text-xs text-fg-muted">
              {data.history.map((h, i) => <li key={`${h.at}-${i}`}>{h.at.slice(0, 16).replace("T", " ")} · {h.why}</li>)}
            </ul>
          </section>
        </div>
      )}
    </Dialog>
  );
}
