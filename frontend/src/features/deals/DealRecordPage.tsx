import { Link, useLocation, useParams } from "react-router-dom";

import { useGetDeal, useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Page, Skeleton } from "@/shared/ui";
import { DealRecord, type Back } from "./DealRecord";

const FIVE_MINUTES = 5 * 60_000;

/** Back to the pipeline with its filters, or to the record the rep came from. */
function backFrom(state: unknown): Back {
  const { from, backTo, backLabel } = (state ?? {}) as { from?: unknown; backTo?: unknown; backLabel?: unknown };
  if (typeof backTo === "string" && backTo.startsWith("/") && !backTo.startsWith("//")) {
    return { to: backTo, label: typeof backLabel === "string" ? backLabel : "Back" };
  }
  return { to: `/deals${typeof from === "string" && from.startsWith("?") ? from : ""}`, label: "Pipeline" };
}

export function DealRecordPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const { data: me } = useMe();
  const deal = useGetDeal(id);
  const { data: options } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const back = backFrom(location.state);

  if (deal.isLoading) {
    return (
      <Page className="gap-4 p-4 md:p-6">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-7 w-80" />
        <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-20" />
          ))}
        </div>
        <Skeleton className="h-64" />
      </Page>
    );
  }
  if (deal.error || !deal.data) {
    const missing = isApiError(deal.error) && deal.error.status === 404;
    return (
      <Page className="justify-center">
        {missing ? (
          <EmptyState
            title="Deal not found"
            description="It may have been deleted. An admin can restore it from Settings → Trash."
            action={
              <Button asChild>
                <Link to={back.to}>Back to {back.label === "Pipeline" ? "the pipeline" : back.label}</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState title="Couldn't load this deal" action={<Button onClick={() => void deal.refetch()}>Try again</Button>} />
        )}
      </Page>
    );
  }
  return <DealRecord deal={deal.data} options={options} team={team} me={me} back={back} />;
}

export default DealRecordPage;
