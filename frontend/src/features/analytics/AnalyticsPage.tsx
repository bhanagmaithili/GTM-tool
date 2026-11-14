import { useQueryClient } from "@tanstack/react-query";
import { ChartColumnBig } from "lucide-react";
import { useState } from "react";
import { Navigate, NavLink, useParams } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { IconMark, Page, PageHeader } from "@/shared/ui";
import { HowWeCount } from "./HowWeCount";
import { CampaignsTab } from "./campaigns/CampaignsTab";
import { AccountsView } from "./journey/AccountsView";
import { ActivityView } from "./journey/ActivityView";
import { DealsView } from "./journey/DealsView";
import { FunnelView } from "./journey/FunnelView";
import { MyNumbers } from "./journey/MyNumbers";
import { ProspectingView } from "./journey/ProspectingView";
import { SourcingView } from "./journey/SourcingView";
import { QuotaView } from "./quota/QuotaView";
import { ScopeBar } from "./ScopeBar";
import { scopeLabel, useAnalyticsScope } from "./useAnalyticsScope";

const TABS = [
  { key: "quota", label: "Quota" },
  { key: "overview", label: "Funnel" },
  { key: "sourcing", label: "Sourcing" },
  { key: "accounts", label: "Accounts" },
  { key: "prospecting", label: "Prospecting" },
  { key: "activity", label: "Activity" },
  { key: "campaigns", label: "Campaigns" },
  { key: "deals", label: "Deals" },
] as const;
type TabKey = (typeof TABS)[number]["key"];

// The older tab paths, kept working for old links and bookmarks.
const RENAMED: Record<string, TabKey> = { risk: "deals", pipeline: "deals", forecast: "deals", attainment: "deals", funnel: "deals", team: "activity", "outreach-analysis": "activity" };
const DEALS_VIEW: Record<string, string> = { forecast: "forecast", attainment: "attainment", funnel: "conversion" };
// The SDR incentive board was retired for the sales plan's points (owner decision, 2026-10-28).
const MOVED: Record<string, string> = { incentives: "/plan/team", incentive: "/plan/team" };
const OURS = (key: unknown) => String(key).startsWith("analytics-") || String(key).startsWith("/api/v2/analytics");
// AEs and SDRs get their own numbers, unless they've been given everyone's scorecards.
const REP_ROLES = new Set(["ae", "sdr", "agency"]);

/** Sales analytics from sourcing to won for the people who steer the team, and each rep's own numbers. */
export function AnalyticsPage() {
  const { tab: picked } = useParams();
  const { data: me } = useMe();
  const { scope, update, search } = useAnalyticsScope();
  const queryClient = useQueryClient();
  const [refreshing, setRefreshing] = useState(false);
  const repOnly = Boolean(me && REP_ROLES.has(me.role) && !me.capabilities?.includes("view_team_scorecards"));
  // Reviewers start at what's waiting on them; everyone else at the whole funnel.
  const reviewer = me?.role === "admin" && (me.capabilities?.includes("review_sales_sourcing") || me.capabilities?.includes("review_partner_sourcing"));
  const raw = picked ?? (reviewer ? "sourcing" : "quota");
  const tab: TabKey = TABS.some((t) => t.key === raw) ? (raw as TabKey) : "quota";

  if (MOVED[raw]) return <Navigate to={MOVED[raw]} replace />;
  if (RENAMED[raw]) {
    const next = new URLSearchParams(search);
    if (DEALS_VIEW[raw]) next.set("view", DEALS_VIEW[raw]);
    const query = next.toString();
    return <Navigate to={`/sales-analytics/${RENAMED[raw]}${query ? `?${query}` : ""}`} replace />;
  }

  const refresh = async () => {
    setRefreshing(true);
    try {
      // Every view reads its own endpoints; refetch whatever is on screen.
      await queryClient.invalidateQueries({ predicate: (query) => OURS(query.queryKey[0]) });
    } finally {
      setRefreshing(false);
    }
  };

  // A rep's period choice only changes the activity numbers, so their page puts it just above those; everyone else keeps it at the top.
  const scopeBar = <ScopeBar scope={scope} update={update} periodOnly={repOnly} refreshing={refreshing} onRefresh={() => void refresh()} />;

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ChartColumnBig />
          </IconMark>
        }
        title={repOnly ? "My numbers" : "Sales analytics"}
        description={scopeLabel(scope)}
        actions={<HowWeCount />}
      />
      {repOnly || tab === "quota" ? null : scopeBar}
      {repOnly ? null : (
        <nav aria-label="Analytics views" className="flex gap-1 overflow-x-auto border-b border-line px-4 md:px-6">
          {TABS.map((t) => (
            <NavLink
              key={t.key}
              data-tour={`analytics-tab-${t.key}`}
              to={`/sales-analytics/${t.key}${search ? `?${search}` : ""}`}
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
      )}
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        {repOnly || tab === "quota" ? <QuotaView /> : null}
        {repOnly ? <MyNumbers scope={scope} bar={scopeBar} /> : null}
        {!repOnly && me && tab === "overview" ? <FunnelView scope={scope} /> : null}
        {!repOnly && me && tab === "sourcing" ? <SourcingView scope={scope} /> : null}
        {!repOnly && me && tab === "accounts" ? <AccountsView scope={scope} /> : null}
        {!repOnly && me && tab === "prospecting" ? <ProspectingView scope={scope} /> : null}
        {!repOnly && me && tab === "activity" ? <ActivityView scope={scope} /> : null}
        {!repOnly && me && tab === "campaigns" ? <CampaignsTab scope={scope} /> : null}
        {!repOnly && me && tab === "deals" ? <DealsView scope={scope} /> : null}
      </div>
    </Page>
  );
}

export default AnalyticsPage;
