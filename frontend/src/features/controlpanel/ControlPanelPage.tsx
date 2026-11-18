import { SlidersHorizontal } from "lucide-react";
import { Link, Navigate, NavLink, useParams } from "react-router-dom";

import { useControlOverview } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import { cn } from "@/shared/lib/cn";
import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Button, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { HowItFeedsTab } from "./HowItFeedsTab";
import { LeadFeedsTab } from "./LeadFeedsTab";
import { MotionPage } from "./MotionPage";
import { OverviewTab } from "./OverviewTab";
import { VERDICT_DOT } from "./parts";
import { PERIODS, usePersisted, type Period } from "./useUiState";

const base = "/marketing/control";

/**
 * The marketing plan: motions, channels and the action items under them. For marketing admins only (the server refuses everyone else).
 * The period switch and the folded sections are remembered per person in this browser. This slice only reads.
 */
export default function ControlPanelPage() {
  const { tab = "overview" } = useParams();
  const { data: me } = useMe();
  const [period, setPeriod] = usePersisted<Period>("period", "week");
  const query = useControlOverview({ period });
  if (me && !meCan(me, "marketing_admin")) return <Navigate to="/marketing" replace />;
  const periodText = PERIODS.find((p) => p.value === period)?.label.toLowerCase() ?? period;
  const data = query.data;
  const motion = data?.motions.find((m) => m.key === tab);
  const tabs = [
    { key: "overview", label: "Overview", dot: null as string | null },
    ...(data?.motions ?? []).map((m) => ({ key: m.key, label: m.letter ? `${m.letter}. ${m.name}` : m.name, dot: m.verdict ?? null })),
    { key: "how-it-feeds", label: "How it feeds", dot: null },
    { key: "lead-feeds", label: "Lead feeds", dot: null },
  ];
  return (
    <Page>
      <PageHeader
        title="Control panel"
        icon={<IconMark><SlidersHorizontal /></IconMark>}
        description="The marketing plan lives here. Owners execute it from their own pages, and what they do flows back into these pages. Visible to Rakesh and Raghav only."
        actions={<Segmented label="Period" options={PERIODS} value={period} onChange={setPeriod} />}
      />
      <div className="flex flex-col gap-4 px-4 py-4 md:px-6">
        <nav aria-label="Control panel sections" className="flex flex-wrap gap-x-1 border-b border-line">
          {tabs.map((t) => (
            <NavLink key={t.key} to={`${base}/${t.key}`} className={({ isActive }) => cn("flex min-h-10 shrink-0 items-center gap-2 border-b-2 px-3 text-sm", isActive || (t.key === "overview" && tab === "overview") ? "border-accent font-medium text-fg" : "border-transparent text-fg-muted hover:text-fg")}>
              {t.dot ? <span aria-hidden className={cn("size-2 rounded-full", VERDICT_DOT[t.dot])} /> : null}
              {t.label}
            </NavLink>
          ))}
        </nav>
        {tab === "how-it-feeds" ? <HowItFeedsTab /> : tab === "lead-feeds" ? <LeadFeedsTab /> : tab === "google-sync" ? <p className="text-sm text-fg-muted">The Google sync moved to <Link to="/settings/integrations" className="text-accent underline">Settings &gt; Integrations</Link>, where every tool key now lives.</p> : query.isPending ? <Skeleton className="h-64 w-full" /> : query.isError || !data ? (
          <ErrorState title="The Control panel could not load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} />
        ) : tab === "overview" ? <OverviewTab data={data} periodText={periodText} period={period} /> : motion ? <MotionPage motionKey={tab} period={period} periodText={periodText} /> : <Navigate to={`${base}/overview`} replace />}
      </div>
    </Page>
  );
}
