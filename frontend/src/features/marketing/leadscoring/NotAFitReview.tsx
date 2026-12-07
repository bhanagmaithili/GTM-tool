import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Card, EmptyState, ErrorState, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { type WaitingLead, useDecideNotAFit, useMeCan, useNotAFit } from "./leadScoringApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.");

function Row({ lead }: { lead: WaitingLead }) {
  const { confirm, overturn } = useDecideNotAFit();
  const canDecide = useMeCan().data?.not_a_fit;
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const fail = (e: unknown) => toast.error(why(e));
  return (
    <tr className="border-t border-line-subtle align-top">
      <td className="px-4 py-3"><div className="font-medium">{lead.name}</div><div className="text-xs text-fg-muted">{[lead.title, lead.company].filter(Boolean).join(" at ")}</div></td>
      <td className="py-3 pr-3 text-xs text-fg-muted">{lead.source ?? ""}</td>
      <td className="py-3 pr-3"><Tag color={lead.marked_by === "AI" ? "purple" : "gray"}>{lead.marked_by}</Tag></td>
      <td className="py-3 pr-3 text-sm">{lead.reason}</td>
      <td className="py-3 pr-3 text-right whitespace-nowrap">{lead.profile ?? "–"} / {lead.activity}</td>
      <td className="px-4 py-3">
        {!canDecide ? <span className="text-xs text-fg-muted">Decided by Avinash or Raghav</span> : asking ? (
          <div className="flex min-w-56 flex-col gap-1">
            <label className="flex flex-col gap-1 text-xs font-medium">Why overturn?<Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
            <div className="flex gap-1">
              <Button size="sm" disabled={!reason.trim()} loading={overturn.isPending} onClick={() => overturn.mutate({ leadId: lead.lead_id, reason }, { onSuccess: () => toast.success("Overturned. The lead follows the fit path."), onError: fail })}>Overturn</Button>
              <Button size="sm" variant="secondary" onClick={() => setAsking(false)}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-1">
            <Button size="sm" variant="secondary" loading={confirm.isPending} onClick={() => confirm.mutate(lead.lead_id, { onSuccess: () => toast.success("Not a fit confirmed."), onError: fail })}>Confirm Not a fit</Button>
            <Button size="sm" variant="secondary" onClick={() => setAsking(true)}>Overturn</Button>
          </div>
        )}
      </td>
    </tr>
  );
}

/** Leads the rules or the AI marked Not a fit, out of routing until a person decides: Confirm makes it final; Overturn (with a reason) sends the lead down the fit path. Oldest first. */
export function NotAFitReview() {
  const list = useNotAFit();
  if (list.error) return <ErrorState title="The Not a fit list could not be loaded" />;
  if (list.isLoading || !list.data) return <Skeleton className="h-48" />;
  if (!list.data.length) return <EmptyState title="Nothing to review" description="Every lead marked Not a fit has been confirmed or overturned." />;
  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line-subtle px-4 py-2.5">
        <h2 className="text-sm font-medium">{list.data.length} {list.data.length === 1 ? "lead" : "leads"} marked Not a fit, not yet confirmed or overturned</h2>
        <p className="text-xs text-fg-muted">Out of routing until decided. Oldest first.</p>
      </div>
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2">Company and contact</th><th>Source</th><th>Marked by</th><th>Reason</th><th className="pr-3 text-right">Profile / activity</th><th /></tr></thead>
        <tbody>{list.data.map((lead) => <Row key={lead.lead_id} lead={lead} />)}</tbody>
      </table>
      <p className="border-t border-line-subtle px-4 py-2.5 text-xs text-fg-muted">Confirm makes the decision final. Overturn returns the lead to the status it would have had. Not a fit never ends a campaign by itself.</p>
    </Card>
  );
}
