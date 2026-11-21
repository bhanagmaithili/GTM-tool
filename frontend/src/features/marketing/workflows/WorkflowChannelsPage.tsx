import { useState } from "react";
import { Link } from "react-router-dom";

import { useWorkflowChannels, useWorkflowChannelTypes } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { WorkflowChannelRow } from "@/shared/api/generated/model";
import { EmptyState, Page, PageHeader, Segmented, Select, Skeleton, Tag, type TagColor } from "@/shared/ui";
import { LoadFailed } from "../NoAccess";

type View = "overview" | "types";
const STATUS_COLOR: Record<string, TagColor> = { active: "green", paused: "amber", draft: "gray", parked: "gray" };

function Overview() {
  const query = useWorkflowChannels();
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError || !query.data) return <LoadFailed error={query.error} title="The channels could not load" />;
  const rows = query.data.channels.filter((r) => (!category || r.category === category) && (!status || r.status === status) && (!type || r.type_key === type));
  const typeLabels = [...new Map(query.data.channels.map((r) => [r.type_key, r.type_label])).entries()].filter(([k]) => k) as [string, string][];
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All categories</option>{query.data.categories.map((c) => <option key={c} value={c}>{c}</option>)}</Select>
        <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{query.data.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</Select>
        <Select aria-label="Channel type" value={type} onChange={(e) => setType(e.target.value)}><option value="">Any type</option>{typeLabels.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        <span className="text-xs text-fg-muted">{rows.length} of {query.data.channels.length} channels</span>
      </div>
      {rows.length === 0 ? <EmptyState title="No channel matches" description="Change a filter to see more." /> : (
        <ul className="divide-y divide-line-subtle rounded-md border border-line-subtle" aria-label="Channels">
          {rows.map((r) => <ChannelRow key={r.id} r={r} />)}
        </ul>
      )}
    </div>
  );
}

function ChannelRow({ r }: { r: WorkflowChannelRow }) {
  return (
    <li>
      <Link to={`/marketing/workflows/channels/${r.id}`} className="grid gap-x-3 gap-y-1 px-3 py-2 hover:bg-surface-overlay md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_auto]">
        <span className="min-w-0"><span className="font-medium">{r.name}</span><span className="block text-xs text-fg-muted">{r.category ?? "No category"} · {r.motion_name}</span></span>
        <span className="text-xs text-fg-muted">{r.type_label ?? "No type"}{r.editable ? "" : " · Phase 2/3"}</span>
        <span className="text-xs text-fg-muted">Feeds {r.feeds.join(", ") || "none"}</span>
        <span className="text-xs">{r.owner?.name ?? <span className="text-fg-subtle">No owner</span>}</span>
        <span className="text-xs text-fg-muted">{r.target_label ?? "No output goal"}{r.editable && r.missing ? ` · ${r.missing} to fill in` : ""}</span>
        <span className="flex items-center gap-1.5"><Tag color={STATUS_COLOR[r.status] ?? "gray"}>{r.status_label}</Tag>{r.new_flow ? <Tag color="blue">New flow</Tag> : null}</span>
      </Link>
    </li>
  );
}

function Types() {
  const query = useWorkflowChannelTypes();
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError || !query.data) return <LoadFailed error={query.error} title="The channel types could not load" />;
  return (
    <ul className="grid gap-3 md:grid-cols-2" aria-label="Channel types">
      {query.data.map((t) => (
        <li key={t.key} className="rounded-md border border-line-subtle p-3">
          <div className="flex items-center justify-between gap-2"><span className="font-medium">{t.label}</span><span className="text-xs text-fg-muted">{t.channels} {t.channels === 1 ? "channel" : "channels"}{t.editable ? "" : " · Phase 2/3"}</span></div>
          <p className="text-xs text-fg-muted">Unit of work: {t.unit}</p>
          <p className="mt-2 text-xs"><span className="font-medium">Setup sections:</span> {t.sections.join(", ")}</p>
          <p className="mt-1 text-xs"><span className="font-medium">Default steps:</span> {t.steps.length ? t.steps.join(" → ") : "none (a feed with rules)"}</p>
        </li>
      ))}
    </ul>
  );
}

/** Workflows, Channels: all 52 channels (Overview and config) or the 13 channel types, with one two-way switch and dropdown filters. Raghav and the CEO only. Reads only; each row opens its setup page. */
export function WorkflowChannelsPage() {
  const [view, setView] = useState<View>("overview");
  return (
    <Page>
      <PageHeader title="Channels" description="Every channel and how it is set up. The category and type come from the channel list; the owner, approver and status are the plan's own."
        actions={<Segmented label="View" value={view} onChange={setView} options={[{ value: "overview", label: "Overview and config" }, { value: "types", label: "Channel types" }]} />} />
      <div className="p-4 md:p-6">{view === "overview" ? <Overview /> : <Types />}</div>
    </Page>
  );
}

export default WorkflowChannelsPage;
