import { useState } from "react";

import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Link } from "react-router-dom";

import { Button, ErrorState, Page, PageHeader, Skeleton } from "@/shared/ui";
import { FindingsTable } from "./FindingsTable";
import { Notice } from "./Notice";
import { Outcome } from "./Outcome";
import { failed, type Said } from "./said";
import { useRunAudit, useSiteAudit } from "./organicApi";
import { RunsTable } from "./RunsTable";
import { SearchConsoleCard } from "./SearchConsoleCard";
import { SiteDefaultMetaCard } from "./SiteDefaultMetaCard";
import { Stats } from "./Stats";
import { clock, num, weekdayDay } from "./fmt";

const TONE = { info: "info", warn: "warn", bad: "bad" } as const;

/** Site audit (technical SEO): problems that cost us visibility, in order of weight. Findings are suggestions until a person acts on them. Nothing posts, sends or publishes. */
export default function SiteAuditPage() {
  const query = useSiteAudit();
  const me = useMe().data;
  const mayRun = !me || meCan(me, "marketing_admin"); // while we cannot tell who this is, the button stays as it was; the API still refuses a non-admin
  const run = useRunAudit();
  const [refused, setRefused] = useState<Said | null>(null);
  const data = query.data;
  const press = async () => {
    setRefused(null);
    try {
      await run.mutateAsync();
      setRefused({ tone: "ok", text: "Started. It shows under Runs when it finishes. Nothing is posted or sent." });
    } catch (error) {
      setRefused(failed(error));
    }
  };
  const lastDone = data?.runs.find((r) => r.status === "done")?.at ?? null;
  return (
    <Page>
      <PageHeader
        title="Site audit"
        description="Technical problems that cost us visibility, in order of weight. Runs on the schedule set on the channel; findings are suggestions until someone acts on them."
        actions={<div className="flex flex-wrap gap-2"><Link to="/marketing/workflows" className="inline-flex h-8 items-center rounded-md border border-line px-3 text-sm">Open channel setup</Link><Button variant="primary" disabled={run.isPending || !mayRun} onClick={() => void press()}>Run the audit now</Button>{mayRun ? null : <span className="self-center text-xs text-fg-muted">Only a marketing admin can run this</span>}</div>}
      />
      <div className="flex flex-col gap-4 p-4 md:px-6">
        {query.isLoading ? <Skeleton className="h-40 w-full" /> : null}
        {query.isError ? <ErrorState title="The site audit did not load" description="Nothing was changed. Try again in a moment." /> : null}
        <Outcome said={refused} />
        {data ? (
          <>
            {data.banner ? <Notice tone={TONE[data.banner.kind]}>{data.banner.text}</Notice> : null}
            <Stats label="Summary" items={[
              { value: data.next_run ? weekdayDay(data.next_run) : "Not scheduled", label: data.next_run ? `Next run, ${clock(data.next_run)}` : "Next run" },
              { value: num(data.stats.open), label: "Open findings" }, { value: `${data.stats.high} / ${data.stats.medium} / ${data.stats.low}`, label: "High / Medium / Low" },
              { value: num(data.stats.pages_checked), label: "Pages checked last run" }, { value: String(data.stats.fixed_since), label: "Fixed since last run" }]} />
            <FindingsTable findings={data.findings} hiddenCount={data.hidden_count} threshold={data.threshold ?? ""} pages={data.stats.pages_checked} lastRunAt={lastDone} />
            <RunsTable title="Runs" runs={data.runs} withWhat />
            <SearchConsoleCard sc={data.search_console} />
            <SiteDefaultMetaCard />
          </>
        ) : null}
      </div>
    </Page>
  );
}
