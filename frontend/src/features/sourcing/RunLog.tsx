import { useState } from "react";

import { useListSourcingRuns } from "@/shared/api/generated/sourcing/sourcing";
import type { ListSourcingRunsParams, RunRead } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Pagination, Skeleton, Tag } from "@/shared/ui";
import { RUN_STATUS_LABEL, runFacts, runSummary, runTone } from "./runLabels";

const PAGE = 20;

const SLOT_LABEL: Record<string, string> = { "intent.tracking": "Intent", "events.participation": "Events", prospecting: "Prospecting" };

function RunEntry({ run }: { run: RunRead }) {
  const [open, setOpen] = useState(false);
  const facts = runFacts(run);
  const skipped = run.skipped as { domain?: string; company?: string; match?: string; matched_name?: string; reason?: string }[];
  const hasMore = facts.length > 0 || run.issues.length > 0 || skipped.length > 0;
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-sm font-medium text-fg">{run.motion ?? SLOT_LABEL[run.job_slot] ?? run.job_slot}</span>
        <Badge tone={runTone(run.status)}>{RUN_STATUS_LABEL[run.status]}</Badge>
        {run.is_test ? <Tag color="purple">Test</Tag> : null}
        {run.shortfall ? <Badge tone="warning">Below target</Badge> : null}
        {run.counts.partial ? <Badge tone="warning">Partial results</Badge> : null}
        {run.health_ok === false && run.issues.length ? <Badge tone="warning">{run.issues.length} {run.issues.length === 1 ? "issue" : "issues"}</Badge> : null}
        <span className="text-sm text-fg-muted">{runSummary(run)}</span>
        <span className="ml-auto text-xs text-fg-subtle">
          {run.scheduled ? "Scheduled" : (run.started_by?.name ?? "Someone")} · {formatRelative(run.queued_at)}
        </span>
      </div>
      {run.error ? <p className="mt-1 text-xs break-words text-danger">{run.error}</p> : null}
      {hasMore ? (
        <Button size="sm" variant="ghost" className="-ml-2 mt-1" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
          {open ? "Hide details" : "Details"}
        </Button>
      ) : null}
      {open ? (
        <div className="mt-2 flex flex-col gap-3 text-xs">
          {facts.length ? (
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
              {facts.map((fact) => (
                <div key={fact.label} className="min-w-0">
                  <dt className="text-fg-muted">{fact.label}</dt>
                  <dd className="break-words text-fg tabular-nums">{fact.value}</dd>
                </div>
              ))}
            </dl>
          ) : null}
          {run.issues.length ? (
            <div>
              <p className="font-medium text-fg">Issues</p>
              <ul className="mt-1 flex flex-col gap-1 text-fg-muted">
                {run.issues.map((issue, index) => (
                  <li key={index} className="break-words">
                    {[issue.round !== null && issue.round !== undefined ? `Round ${issue.round}` : null, issue.step, issue.type, issue.source_id, issue.error].filter(Boolean).join(" · ")}
                    {issue.recovered ? " (recovered)" : ""}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {skipped.length ? (
            <div>
              <p className="font-medium text-fg">Dropped before the queue</p>
              <ul className="mt-1 flex flex-col gap-1 text-fg-muted">
                {skipped.map((entry, index) => (
                  <li key={index} className="break-words">
                    {entry.company || entry.domain} ({entry.domain}): {entry.reason === "skipped_invalid" ? "no usable domain" : `matches ${entry.matched_name ?? "a CRM record"} by ${entry.match}`}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {run.execution_id ? <p className="break-all text-fg-subtle">Studio execution {run.execution_id}</p> : null}
        </div>
      ) : null}
    </li>
  );
}

/** Every Studio run, newest first, with what it found and what went wrong. */
export function RunLog({ section }: { section?: ListSourcingRunsParams["section"] }) {
  const [offset, setOffset] = useState(0);
  const query = useListSourcingRuns({ section, limit: PAGE, offset }, { query: { refetchInterval: 30_000 } });
  if (query.isLoading) return <Skeleton className="m-4 h-40" />;
  if (query.error || !query.data) return <ErrorState title="The run log didn't load" />;
  if (!query.data.total) return <EmptyState title="No runs yet" description="Runs appear here as soon as they're queued." />;
  return (
    <>
      <ul className="divide-y divide-line-subtle">
        {query.data.items.map((run) => (
          <RunEntry key={run.id} run={run} />
        ))}
      </ul>
      <Pagination total={query.data.total} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
    </>
  );
}
