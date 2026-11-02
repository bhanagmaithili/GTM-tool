import type { AnalyticsScope } from "./useAnalyticsScope";

/** What every analytics view gets: the page's scope. */
export interface TabProps {
  scope: AnalyticsScope;
}
