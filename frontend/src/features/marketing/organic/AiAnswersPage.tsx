import { useState } from "react";

import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Link } from "react-router-dom";

import { Button, ErrorState, Page, PageHeader, Skeleton } from "@/shared/ui";
import { GapsTable } from "./GapsTable";
import { Notice } from "./Notice";
import { Outcome } from "./Outcome";
import { failed, type Said } from "./said";
import { useAiAnswers, useRunMonitor } from "./organicApi";
import { PublishedTable } from "./PublishedTable";
import { RunsTable } from "./RunsTable";
import { Stats } from "./Stats";
import { TrendChart } from "./TrendChart";
import { day, num, weekday } from "./fmt";
import { NEVER_RAN } from "./words";

const TONE = { info: "info", warn: "warn", bad: "bad" } as const;

/** AI answers (AEO): are AI engines citing Beacon, and for which questions are they not. Reads only; the monitor run, Add to Plan, Ignore and Reopen are buttons a person presses. Nothing posts, sends or publishes. */
export default function AiAnswersPage() {
  const query = useAiAnswers();
  const me = useMe().data;
  const mayRun = !me || meCan(me, "marketing_admin"); // while we cannot tell who this is, the button stays as it was; the API still refuses a non-admin
  const run = useRunMonitor();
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
  return (
    <Page>
      <PageHeader
        title="AI answers"
        description={data ? `Are AI engines citing Beacon, and for which questions are they not? ${data.week_of ? `Week of ${day(data.week_of)} · ` : ""}${data.last_read_at ? `read from BeaconTrack on ${day(data.last_read_at)}` : "not read yet"}${data.next_read ? ` · next read ${weekday(data.next_read)}` : ""}.` : "Are AI engines citing Beacon, and for which questions are they not?"}
        actions={<div className="flex flex-wrap gap-2"><Link to="/marketing/workflows" className="inline-flex h-8 items-center rounded-md border border-line px-3 text-sm">Open channel setup</Link><Button variant="primary" disabled={run.isPending || !mayRun} onClick={() => void press()}>Run the monitor now</Button>{mayRun ? null : <span className="self-center text-xs text-fg-muted">Only a marketing admin can run this</span>}</div>}
      />
      <div className="flex flex-col gap-4 p-4 md:px-6">
        {query.isLoading ? <Skeleton className="h-40 w-full" /> : null}
        {query.isError ? <ErrorState title="AI answers did not load" description="Nothing was changed. Try again in a moment." /> : null}
        <Outcome said={refused} />
        {data ? (
          <>
            {data.banner ? <Notice tone={TONE[data.banner.kind]}>{data.banner.text}</Notice> : !data.last_read_at && data.runs.length === 0 ? <Notice tone="info">{NEVER_RAN}</Notice> : null}
            <Stats label="This week" items={[{ value: num(data.prompts_tracked), label: "Prompts tracked" }, { value: num(data.citations.chatgpt), label: "Citations, ChatGPT" }, { value: num(data.citations.claude), label: "Citations, Claude" }, { value: num(data.citations.google_aio), label: "Citations, Google AI Overviews" }, { value: data.mention_rate === null ? "Not read yet" : `${data.mention_rate}%`, label: "Mention rate, all engines" }]} />
            <TrendChart trend={data.trend} />
            <GapsTable gaps={data.gaps} />
            <PublishedTable rows={data.published} />
            <RunsTable title="Monitor runs" runs={data.runs} />
          </>
        ) : null}
      </div>
    </Page>
  );
}
