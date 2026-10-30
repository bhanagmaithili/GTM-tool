import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChartColumnBig } from "lucide-react";
import { useState } from "react";
import { Navigate, NavLink, useParams } from "react-router-dom";

import { salesDashboard } from "@/shared/api/legacyDashboard";
import { cn } from "@/shared/lib/cn";
import { formatDay } from "@/shared/lib/format";
import { IconMark, Page, PageHeader } from "@/shared/ui";
import { AttainmentTab } from "./AttainmentTab";
import { ForecastTab } from "./ForecastTab";
import { FunnelTab } from "./FunnelTab";
import { HowWeCount } from "./HowWeCount";
import { OverviewTab } from "./OverviewTab";
import { PipelineTab } from "./PipelineTab";
import { ScopeBar } from "./ScopeBar";
import { TeamTab } from "./TeamTab";
import { scopeLabel, useAnalyticsScope } from "./useAnalyticsScope";

const TABS = [
  { key: "overview", label: "Overview" },
  { key: "pipeline", label: "Pipeline" },
  { key: "forecast", label: "Forecast" },
  { key: "attainment", label: "Attainment" },
  { key: "funnel", label: "Funnel" },
  { key: "team", label: "Team" },
] as const;
type TabKey = (typeof TABS)[number]["key"];

// The classic page's tab paths, kept working for old links and bookmarks. Outreach
// Analysis listed reps, not accounts; its numbers are in Team's rep spotlight now.
const RENAMED: Record<string, TabKey> = { risk: "pipeline", "outreach-analysis": "team" };
// The SDR incentive board was retired for the sales plan's points (owner decision, 2026-10-28).
const MOVED: Record<string, string> = { incentives: "/plan/team", incentive: "/plan/team" };
const OURS = (key: unknown) => String(key).startsWith("analytics-") || String(key).startsWith("/api/v2/analytics");
// The classic dashboard payload is heavy; only the views that read it fetch it.
const NEEDS_DASHBOARD = new Set<TabKey>(["overview", "pipeline", "funnel", "team"]);

/** Sales analytics for the people who steer the team: what happened, what's coming, where it leaks, and who's driving it. */
export function AnalyticsPage() {
  const { tab: raw = "overview" } = useParams();
  const { scope, update, search } = useAnalyticsScope();
  const queryClient = useQueryClient();
  const [refreshing, setRefreshing] = useState(false);
  const tab: TabKey = TABS.some((t) => t.key === raw) ? (raw as TabKey) : "overview";
  const needsDashboard = !RENAMED[raw] && NEEDS_DASHBOARD.has(tab);
  const dashboard = useQuery({
    queryKey: ["sales-dashboard", scope],
    queryFn: () => salesDashboard(scope),
    placeholderData: keepPreviousData,
    staleTime: 45_000,
    enabled: needsDashboard,
  });

  if (MOVED[raw]) return <Navigate to={MOVED[raw]} replace />;
  if (RENAMED[raw]) return <Navigate to={`/sales-analytics/${RENAMED[raw]}${search ? `?${search}` : ""}`} replace />;

  const refresh = async () => {
    setRefreshing(true);
    try {
      if (needsDashboard) queryClient.setQueryData(["sales-dashboard", scope], await salesDashboard(scope, true));
      // The other views read their own endpoints; refetch whatever is on screen.
      await queryClient.invalidateQueries({ predicate: (query) => OURS(query.queryKey[0]) });
    } finally {
      setRefreshing(false);
    }
  };
  const props = { scope, dashboard: dashboard.data, loading: dashboard.isLoading, error: dashboard.error, stale: dashboard.isPlaceholderData };
  const fetching = refreshing || dashboard.isFetching;

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ChartColumnBig />
          </IconMark>
        }
        title="Sales analytics"
        description={`${scopeLabel(scope)}${dashboard.data ? ` · ${formatDay(dashboard.data.from_date)} to ${formatDay(dashboard.data.to_date)}` : ""}`}
        actions={<HowWeCount />}
      />
      <ScopeBar scope={scope} update={update} asOf={dashboard.data?.generated_at} refreshing={fetching} onRefresh={() => void refresh()} />
      <nav aria-label="Analytics views" className="flex gap-1 overflow-x-auto border-b border-line px-4 md:px-6">
        {TABS.map((t) => (
          <NavLink
            key={t.key}
            to={`/sales-analytics/${t.key === "overview" ? "" : t.key}${search ? `?${search}` : ""}`}
            end
            className={() =>
              cn(
                "-mb-px border-b-2 px-3 py-2.5 text-sm whitespace-nowrap transition-colors",
                t.key === tab ? "border-fg font-medium text-fg" : "border-transparent text-fg-muted hover:text-fg",
              )
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        {tab === "overview" ? <OverviewTab {...props} /> : null}
        {tab === "pipeline" ? <PipelineTab {...props} /> : null}
        {tab === "forecast" ? <ForecastTab {...props} /> : null}
        {tab === "attainment" ? <AttainmentTab {...props} /> : null}
        {tab === "funnel" ? <FunnelTab {...props} /> : null}
        {tab === "team" ? <TeamTab {...props} /> : null}
      </div>
    </Page>
  );
}

export default AnalyticsPage;
