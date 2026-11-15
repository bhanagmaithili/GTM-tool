import { useGetAnalyticsUnassignedActivity } from "@/shared/api/generated/analytics/analytics";
import { Dialog } from "@/shared/ui";
import { ActivityRowsList, PAGE, useActivityQuery } from "../ActivityRowsList";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

/** The calls, emails and LinkedIn touches that count for nobody's row: the list is the pass that counted them, so its total is the Activity tab's Unassigned figure. */
export function UnassignedTouchesSheet({ scope, onClose }: { scope: AnalyticsScope; onClose: () => void }) {
  const controls = useActivityQuery();
  const { data, isLoading, isError } = useGetAnalyticsUnassignedActivity({ ...v2Params(scope), q: controls.query.q || undefined, channel: controls.query.channel || undefined, offset: controls.query.offset, limit: PAGE });
  return (
    <Dialog open side="right" className="w-[min(46rem,100vw)]" onOpenChange={(open) => !open && onClose()} title="Unassigned touches" description={`${scopeLabel(scope)} · nobody's number holds these, so someone should own the account or attach the person to one`}>
      <ActivityRowsList data={data} isLoading={isLoading} isError={isError} controls={controls} />
    </Dialog>
  );
}
