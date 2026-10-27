import type { SalesDashboard } from "@/shared/api/legacyDashboard";
import type { AnalyticsScope } from "./useAnalyticsScope";

/** What every analytics view gets: the page's scope and the shared dashboard payload. */
export interface TabProps {
  scope: AnalyticsScope;
  dashboard: SalesDashboard | undefined;
  loading: boolean;
  error: unknown;
  /** True while the previous scope's numbers are still showing during a refetch. */
  stale: boolean;
}
