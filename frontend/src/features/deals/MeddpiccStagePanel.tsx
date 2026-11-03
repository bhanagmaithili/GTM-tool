import { ArrowRight, CheckCircle2 } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { useListPendingMeddpicc } from "@/shared/api/generated/meddpicc/meddpicc";
import type { DealDetail, Readiness } from "@/shared/api/generated/model";
import { Button } from "@/shared/ui";
import { itemLine } from "./readiness";
import { StageRequestPanel } from "./StageRequestPanel";
import { useMoveDeal } from "./useMoveDeal";
import { useRefreshDeals } from "./useRefreshDeals";

interface Props {
  deal: DealDetail;
  readiness: Readiness | undefined;
  reading: boolean;
  readAgain: () => Promise<unknown>;
}

/** From the morning reminder: the AE's next deal that's behind, so they can work down the list. */
function NextPending({ deal }: { deal: DealDetail }) {
  const [params] = useSearchParams();
  const walking = params.get("pending") === "1";
  const list = useListPendingMeddpicc(deal.owner ? { owner: deal.owner.id } : undefined, { query: { enabled: walking } });
  const deals = list.data?.deals ?? [];
  if (!walking || !deals.length) return null;
  const at = deals.findIndex((row) => row.id === deal.id);
  const next = deals[at + 1] ?? (at === -1 ? deals[0] : undefined);
  if (!next) return <span className="text-xs text-fg-muted">That&apos;s the last of {deals.length} pending.</span>;
  const position = at === -1 ? 1 : at + 2;
  return (
    <Button size="sm" asChild data-tour="next-pending-deal">
      <Link to={`/deals/${next.id}?tab=meddpicc&pending=1`}>
        Next pending deal ({position} of {deals.length}) <ArrowRight aria-hidden />
      </Link>
    </Button>
  );
}

/** What the deal's own stage asks of MEDDPICC and what's short, any request waiting on the Head of Sales, and the next pending deal. */
export function MeddpiccStagePanel({ deal, readiness, reading, readAgain }: Props) {
  const move = useMoveDeal();
  const refresh = useRefreshDeals();
  if (!readiness || (readiness.exempt && !readiness.request)) return null;
  const short = readiness.items.filter((item) => item.state !== "ok");
  const request = readiness.request;
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line px-4 py-3" data-tour="meddpicc-stage-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {short.length ? (
          <p className="text-sm text-fg">
            <span className="font-medium text-warning">MEDDPICC pending for {readiness.stage_label}:</span> {short.map((item) => `${item.label} (${itemLine(item)})`).join("; ")}.
          </p>
        ) : readiness.items.length ? (
          <p className="flex items-center gap-1.5 text-sm font-medium text-success">
            <CheckCircle2 aria-hidden className="size-4" /> It has what {readiness.stage_label} asks, with notes that back it.
          </p>
        ) : (
          <span />
        )}
        <div className="flex flex-wrap items-center gap-2">
          {short.length ? (
            <Button size="sm" loading={reading} onClick={() => void readAgain()}>
              Check the notes again
            </Button>
          ) : null}
          <NextPending deal={deal} />
        </div>
      </div>
      {reading ? <p className="text-xs text-fg-muted">Beacon AI is reading the notes…</p> : null}
      {readiness.read_note ? <p className="text-xs text-warning">{readiness.read_note}</p> : null}
      {request ? (
        <StageRequestPanel
          dealId={deal.id}
          readiness={readiness}
          busy={move.isPending}
          onApprove={(requestId, note) =>
            move.mutate({ dealId: deal.id, dealName: deal.name, accountId: deal.account?.id ?? null, to: request.to_stage, toLabel: request.to_label, override: { requestId, note } })
          }
          onChanged={() => refresh(deal.id)}
        />
      ) : null}
    </div>
  );
}
