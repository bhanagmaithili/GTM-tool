import { useQueryClient } from "@tanstack/react-query";
import { Download, History, Radar, Search, ShieldAlert, TestTube2, Upload } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useListRepNotAFit } from "@/shared/api/generated/accounts/accounts";
import { useListPausesToReview } from "@/shared/api/generated/outreach/outreach";
import { useListOlderAccounts } from "@/shared/api/generated/migration/migration";
import { exportSourcingQueue, getExportSourcingQueueXlsxUrl, getGetSourcingOverviewQueryKey, getListSourcingRunsQueryKey, startSourcingRun, useGetSourcingOverview, useListIgnoredSourcedAccounts } from "@/shared/api/generated/sourcing/sourcing";
import type { GetSourcingOverviewSection, MotionOverview } from "@/shared/api/generated/model";
import { apiBlob, isApiError } from "@/shared/api/http";
import { datedFilename, downloadBlob } from "@/shared/lib/csv";
import { formatRelative } from "@/shared/lib/format";
import { useCan, useMe } from "@/shared/session/me";
import { Badge, Button, Dialog, EmptyState, ErrorState, IconMark, Menu, MenuContent, MenuItem, MenuTrigger, Page, PageHeader, Segmented, Skeleton, Tabs, TabsList, TabsTrigger, Tag, toast } from "@/shared/ui";
import { BacklogTab } from "./BacklogTab";
import { ImportAccountsDialog } from "./ImportAccountsDialog";
import { OlderAccounts } from "./OlderAccounts";
import { IgnoredAccounts } from "./IgnoredAccounts";
import { PausesToReview } from "./PausesToReview";
import { RepNotAFit } from "./RepNotAFit";
import { RUN_STATUS_LABEL, runSummary, runTone } from "./runLabels";
import { queueFiltersFrom } from "./queueFilters";
import { ResearchQueue } from "./ResearchQueue";
import { RunLog } from "./RunLog";
import { useRefreshSourcing } from "./useRefreshSourcing";
import { SignalsTab } from "./SignalsTab";
import { TestRunDialog } from "./TestRunDialog";

const CAPABILITY: Record<GetSourcingOverviewSection, string> = { sales: "review_sales_sourcing", partner: "review_partner_sourcing" };
const OLDER_VIEW = "older";
const REP_NOT_A_FIT_VIEW = "rep_not_a_fit";
const PAUSES_VIEW = "pauses";
const IGNORED_VIEW = "ignored";

/** The motion's run going now, or how its last one ended. */
function RunLine({ motion }: { motion: MotionOverview }) {
  const run = motion.active_run ?? motion.last_run;
  if (!run) {
    return <p className="text-xs text-fg-muted">No runs yet. {motion.schedule_on ? `Runs on working days at ${motion.run_time}.` : "The daily run is off."}</p>;
  }
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
      <Badge tone={runTone(run.status)}>{RUN_STATUS_LABEL[run.status]}</Badge>
      {run.is_test ? <Tag color="purple">Test</Tag> : null}
      {run.shortfall ? <Badge tone="warning">Below target</Badge> : null}
      {run.counts.partial ? <Badge tone="warning">Partial results</Badge> : null}
      <span>{runSummary(run)}</span>
      <span className="text-fg-subtle">{formatRelative(run.queued_at)}</span>
      {run.status === "failed" && run.error ? <span className="min-w-0 break-words text-danger">{run.error}</span> : null}
    </div>
  );
}

/** Sales or Partnership Account Sourcing: a research queue per motion, filled from Agent Studio. */
export default function SourcingPage({ section }: { section: GetSourcingOverviewSection }) {
  const { data: me, isLoading: meLoading } = useMe();
  const allowed = useCan(CAPABILITY[section]);
  const [params, setParams] = useSearchParams();
  const queryClient = useQueryClient();
  const refreshSourcing = useRefreshSourcing();
  const overview = useGetSourcingOverview({ section }, { query: { enabled: allowed, refetchInterval: 30_000 } });
  const older = useListOlderAccounts({ query: { enabled: allowed && section === "sales", refetchInterval: 60_000 } });
  const repNotAFit = useListRepNotAFit({ query: { enabled: allowed && section === "sales", refetchInterval: 60_000 } });
  // Reviewing pauses is for admins and the Head of Sales, by role.
  const reviewsPauses = Boolean(me?.is_admin && !me.impersonated_by) && section === "sales";
  const ignoredTotal = useListIgnoredSourcedAccounts({ section: "sales", limit: 1 }, { query: { enabled: allowed && section === "sales", refetchInterval: 60_000 } });
  const ignoredCount = ignoredTotal.data?.counts.all ?? 0;
  const pausesToReview = useListPausesToReview({ query: { enabled: allowed && reviewsPauses, refetchInterval: 60_000 } });
  const [testing, setTesting] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [starting, setStarting] = useState(false);
  const [exporting, setExporting] = useState(false);

  if (meLoading) return <Skeleton className="m-6 h-96" />;
  if (!allowed) {
    return (
      <Page>
        <EmptyState icon={ShieldAlert} title="This section isn't part of your role" description="Ask an admin if you should be reviewing it." />
      </Page>
    );
  }
  if (overview.isLoading) return <Skeleton className="m-6 h-96" />;
  if (overview.error || !overview.data) return <ErrorState title="Sourcing didn't load" />;

  const view = overview.data;
  const current = view.motions.find((motion) => motion.motion === params.get("motion")) ?? view.motions[0];
  const asked = params.get("tab");
  const tab = asked === "backlog" || (asked === "signals" && section === "sales") ? asked : "research";
  const setTab = (next: "research" | "backlog" | "signals") =>
    setParams((before) => {
      const after = new URLSearchParams(before);
      if (next === "research") after.delete("tab");
      else after.set("tab", next);
      return after;
    });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getGetSourcingOverviewQueryKey({ section }) });
    void queryClient.invalidateQueries({ queryKey: getListSourcingRunsQueryKey() });
  };
  const findNew = async () => {
    setStarting(true);
    try {
      await startSourcingRun({ motion: current.motion });
      toast.success(`${current.label}: research queued. It starts within a minute.`);
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the research");
    } finally {
      setStarting(false);
    }
  };
  const exportQueue = async (kind: "csv" | "xlsx") => {
    setExporting(true);
    try {
      const request = { section, motion: current.motion, ...queueFiltersFrom(params) };
      if (kind === "csv") {
        const csv = await exportSourcingQueue(request);
        downloadBlob(datedFilename(`sourcing-${current.motion}`), new Blob(["\uFEFF", csv as unknown as string], { type: "text/csv;charset=utf-8" }));
      } else {
        downloadBlob(datedFilename(`sourcing-${current.motion}`).replace(/\.csv$/, ".xlsx"), await apiBlob(getExportSourcingQueueXlsxUrl(request)));
      }
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't export this queue");
    } finally {
      setExporting(false);
    }
  };
  const runActive = Boolean(current.active_run && !current.active_run.is_test);
  // Accounts assigned long ago that wait for Annie and the reps (spec 31.18). Sales only, as the migration is.
  const olderView = section === "sales" && params.get("motion") === OLDER_VIEW;
  const repNotAFitView = section === "sales" && params.get("motion") === REP_NOT_A_FIT_VIEW;
  const pausesView = reviewsPauses && params.get("motion") === PAUSES_VIEW;
  // Every ignored or set-aside account, across the motions, with Un-ignore (Annie's card, Rakesh 5 Nov).
  const ignoredView = section === "sales" && params.get("motion") === IGNORED_VIEW;
  const olderWaiting = older.data?.items.length ?? 0;

  return (
    <Page className="md:h-full">
      <PageHeader
        icon={
          <IconMark>
            <Radar />
          </IconMark>
        }
        title={view.label}
        actions={
          <>
            <Segmented
              label="Sourcing tab"
              value={tab}
              onChange={setTab}
              options={[
                { value: "research", label: "Account Research" },
                { value: "backlog", label: "Account Backlog" },
                // People Signado and Sales Navigator saw, at companies nobody's watching yet: Annie's to look through.
                ...(section === "sales" ? [{ value: "signals" as const, label: "Signals" }] : []),
              ]}
            />
            {tab === "research" && !olderView && !repNotAFitView && !pausesView ? (
              <>
                <Button size="sm" variant="ghost" onClick={() => setLogOpen(true)}>
                  <History aria-hidden className="size-3.5" /> Run log
                </Button>
                <Menu>
                  <MenuTrigger asChild>
                    <Button size="sm" variant="ghost" disabled={exporting}>
                      <Download aria-hidden className="size-3.5" /> Export
                    </Button>
                  </MenuTrigger>
                  <MenuContent>
                    <MenuItem onSelect={() => void exportQueue("xlsx")}>Excel (.xlsx)</MenuItem>
                    <MenuItem onSelect={() => void exportQueue("csv")}>CSV</MenuItem>
                  </MenuContent>
                </Menu>
                <Button size="sm" variant="ghost" onClick={() => setImporting(true)}>
                  <Upload aria-hidden className="size-3.5" /> Import accounts
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setTesting(true)}>
                  <TestTube2 aria-hidden className="size-3.5" /> Test run
                </Button>
                <Button size="sm" variant="primary" onClick={findNew} disabled={starting || runActive}>
                  <Search aria-hidden className="size-3.5" /> {runActive ? "Research running" : "Find new accounts"}
                </Button>
              </>
            ) : null}
          </>
        }
      />
      {view.waiting_note ? (
        <p role="status" className="border-b border-line bg-tag-amber-bg px-4 py-2 text-xs text-tag-amber-fg md:px-6">
          {view.waiting_note} An admin sets each one up in Settings &gt; Agents &amp; Workflows; nothing is sent to Sales' workflows meanwhile.
        </p>
      ) : !view.connected ? (
        <p role="status" className="border-b border-line bg-tag-amber-bg px-4 py-2 text-xs text-tag-amber-fg md:px-6">
          Agent Studio isn't connected yet, so runs won't start until an admin adds this workflow's webhook.
        </p>
      ) : null}
      {tab === "backlog" ? (
        <BacklogTab section={section} />
      ) : tab === "signals" ? (
        <SignalsTab />
      ) : (
        <>
          <div className="border-b border-line px-4 pt-1 md:px-6">
            <Tabs
              value={olderView ? OLDER_VIEW : repNotAFitView ? REP_NOT_A_FIT_VIEW : pausesView ? PAUSES_VIEW : current.motion}
              onValueChange={(motion) =>
                setParams((before) => {
                  const next = new URLSearchParams(before);
                  next.set("motion", motion);
                  return next;
                })
              }
            >
              <TabsList className="shadow-none" data-tour="research-motions">
                {view.motions.map((motion) => (
                  <TabsTrigger key={motion.motion} value={motion.motion}>
                    {motion.label}
                    {motion.pending_review + motion.resubmitted + motion.agency_review > 0 ? <Tag className="tabular-nums">{motion.pending_review + motion.resubmitted + motion.agency_review}</Tag> : null}
                  </TabsTrigger>
                ))}
                {section === "sales" ? (
                  <TabsTrigger value={OLDER_VIEW} data-tour="older-accounts-tab">
                    Older accounts to review
                    {olderWaiting > 0 ? <Tag className="tabular-nums">{olderWaiting}</Tag> : null}
                  </TabsTrigger>
                ) : null}
                {section === "sales" ? (
                  <TabsTrigger value={REP_NOT_A_FIT_VIEW}>
                    Marked not a fit by reps
                    {repNotAFit.data?.length ? <Tag className="tabular-nums">{repNotAFit.data.length}</Tag> : null}
                  </TabsTrigger>
                ) : null}
                {section === "sales" ? (
                  <TabsTrigger value={IGNORED_VIEW} data-tour="ignored-tab">
                    Ignored
                    {ignoredCount ? <Tag className="tabular-nums">{ignoredCount}</Tag> : null}
                  </TabsTrigger>
                ) : null}
                {reviewsPauses ? (
                  <TabsTrigger value={PAUSES_VIEW}>
                    Pauses to review
                    {pausesToReview.data?.length ? <Tag className="tabular-nums">{pausesToReview.data.length}</Tag> : null}
                  </TabsTrigger>
                ) : null}
              </TabsList>
            </Tabs>
          </div>
          {olderView ? (
            <OlderAccounts />
          ) : repNotAFitView ? (
            <RepNotAFit />
          ) : pausesView ? (
            <PausesToReview />
          ) : ignoredView ? (
            <IgnoredAccounts />
          ) : (
            <>
              <div className="border-b border-line px-4 py-2 md:px-6">
                <RunLine motion={current} />
              </div>
              <ResearchQueue key={current.motion} section={section} motion={current.motion} ignoreDefaults={view.ignore_defaults} />
            </>
          )}
        </>
      )}
      <ImportAccountsDialog section={section} open={importing} onClose={() => setImporting(false)} onImported={refreshSourcing} />
      <TestRunDialog motion={testing ? current.motion : null} label={current.label} defaults={view.test_defaults} onClose={() => setTesting(false)} onStarted={refresh} />
      <Dialog open={logOpen} onOpenChange={setLogOpen} side="right" title="Run log" description={view.label}>
        <div className="-mx-5">
          <RunLog section={section} />
        </div>
      </Dialog>
    </Page>
  );
}
