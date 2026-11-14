import { DesignationFilter } from "@/features/people/DesignationFilter";
import { blankDesignation, designationParams, type DesignationValue } from "@/features/people/designation";
import { Plus, Repeat } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { SequenceSummary } from "@/shared/api/generated/model";
import { useListSequences, useListSequenceTemplates } from "@/shared/api/generated/sequences/sequences";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Person, SearchInput, Segmented, Skeleton, Tag, Toolbar } from "@/shared/ui";
import { KindStrip } from "./KindStrip";
import { SEQUENCE_COLOR } from "./labels";
import { NewSequenceDialog } from "./NewSequenceDialog";
import { useListFilters } from "./useListFilters";


function Row({ sequence, now }: { sequence: SequenceSummary; now: Date }) {
  const inProgress = (sequence.people.active ?? 0) + (sequence.people.paused ?? 0);
  const total = Object.values(sequence.people).reduce((sum, count) => sum + (count ?? 0), 0);
  return (
    <li className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3">
      <div className="min-w-0 flex-1 basis-64">
        <div className="flex flex-wrap items-center gap-2">
          <Link to={`/sequences/${sequence.id}`} className="truncate font-medium text-fg hover:underline">
            {sequence.name}
          </Link>
          <Tag color={SEQUENCE_COLOR[sequence.status] ?? "gray"} dot>
            {sequence.status_label}
            {sequence.version && sequence.status !== "draft" ? ` · v${sequence.version}` : ""}
          </Tag>
          {sequence.has_draft && sequence.version ? <Tag color="blue">Draft changes</Tag> : null}
          {sequence.shared ? null : <Tag>Private</Tag>}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-fg-muted">
          <KindStrip kinds={sequence.kinds} />
          <span>{sequence.step_count ? `${sequence.step_count} steps` : "No steps yet"}</span>
          {sequence.description ? <span className="truncate">· {sequence.description}</span> : null}
        </div>
      </div>
      <dl className="grid grid-cols-3 gap-x-5 text-sm tabular-nums">
        <div>
          <dt className="text-xs text-fg-muted">In it now</dt>
          <dd className="text-fg">{formatNumber(inProgress)}</dd>
        </div>
        <div>
          <dt className="text-xs text-fg-muted">Replied</dt>
          <dd className="text-fg">
            {formatNumber(sequence.replied)}
            {total ? <span className="text-xs text-fg-subtle"> {Math.round((sequence.replied / total) * 100)}%</span> : null}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-fg-muted">Meetings</dt>
          <dd className="text-fg">{formatNumber(sequence.meetings)}</dd>
        </div>
      </dl>
      <div className="flex w-44 flex-col gap-0.5 text-sm">
        <Person name={sequence.owner?.name} />
        <span className="text-xs text-fg-subtle">Changed {formatRelative(sequence.updated_at, now)}</span>
      </div>
    </li>
  );
}

/** Every sequence the viewer can use: the team's shared ones and their own, with how each is doing. */
export default function SequencesPage() {
  const now = useNow();
  const { scope, setScope, query, setQuery } = useListFilters();
  const [creating, setCreating] = useState<string | null>(null);
  const [designation, setDesignation] = useState<DesignationValue>(blankDesignation);
  const sequences = useListSequences({ scope, ...designationParams(designation) });
  const templates = useListSequenceTemplates({ query: { staleTime: Infinity } });
  const needle = query.trim().toLowerCase();
  const rows = (sequences.data ?? []).filter((s) => !needle || `${s.name} ${s.description ?? ""} ${s.owner?.name ?? ""}`.toLowerCase().includes(needle));
  const nothingYet = scope === "all" && !needle && sequences.data?.length === 0;

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Repeat />
          </IconMark>
        }
        title="Sequences"
        meta={sequences.data ? formatNumber(sequences.data.length) : undefined}
        description="Emails, calls and LinkedIn steps on a schedule, in each person's time zone. They stop on their own when someone replies or books a meeting."
        actions={
          <Button variant="primary" size="sm" onClick={() => setCreating("enterprise_outbound")}>
            <Plus /> New sequence
          </Button>
        }
      />
      <Toolbar>
        <Segmented
          label="Show"
          value={scope}
          onChange={setScope}
          options={[
            { value: "all", label: "All" },
            { value: "mine", label: "Mine" },
            { value: "archived", label: "Archived" },
          ]}
        />
        <DesignationFilter value={designation} onChange={setDesignation} />
        <SearchInput value={query} onChange={setQuery} placeholder="Search sequences" aria-label="Search sequences" className="w-full sm:w-64" />
      </Toolbar>
      <div className="px-4 py-5 md:px-6">
        {sequences.isLoading ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 4 }, (_, index) => (
              <Skeleton key={index} className="h-16" />
            ))}
          </div>
        ) : sequences.error ? (
          <ErrorState title="Sequences didn't load" action={<Button onClick={() => void sequences.refetch()}>Try again</Button>} />
        ) : nothingYet ? (
          <div className="flex flex-col items-center gap-4">
            <EmptyState
              title="No sequences yet"
              description="A sequence sends your emails and reminds you to call or message on LinkedIn or WhatsApp, on a schedule, in each person's time zone. It stops by itself when they reply or book a meeting."
              className="pb-2"
            />
            <div className="grid w-full max-w-3xl gap-2 sm:grid-cols-3">
              {templates.data
                ?.filter((t) => t.key !== "blank")
                .slice(0, 3)
                .map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setCreating(t.key)}
                    className="flex flex-col items-start gap-1.5 rounded-lg border border-line px-3 py-2.5 text-left hover:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span className="text-sm font-medium text-fg">{t.name}</span>
                    <span className="text-xs text-fg-muted">{t.summary}</span>
                    <KindStrip kinds={t.kinds} />
                  </button>
                ))}
            </div>
            <Button variant="ghost" onClick={() => setCreating("blank")}>
              Start blank
            </Button>
          </div>
        ) : rows.length ? (
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {rows.map((sequence) => (
              <Row key={sequence.id} sequence={sequence} now={now} />
            ))}
          </ul>
        ) : (
          <EmptyState title={needle ? "No sequence matches" : scope === "archived" ? "Nothing archived" : "None of your own yet"} />
        )}
      </div>
      {creating ? <NewSequenceDialog initialTemplate={creating} onClose={() => setCreating(null)} /> : null}
    </Page>
  );
}
