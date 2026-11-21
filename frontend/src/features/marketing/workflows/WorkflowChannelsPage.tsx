import { useState } from "react";
import { Link } from "react-router-dom";

import { useWorkflowChannels, useWorkflowChannelTypes } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { WorkflowChannelRow } from "@/shared/api/generated/model";
import { Button, EmptyState, Page, PageHeader, Segmented, SearchInput, Select, Skeleton, Tag, type TagColor } from "@/shared/ui";
import { LoadFailed } from "../NoAccess";
import { CategoryTabs } from "./CategoryTabs";
import { ChannelTypesView } from "./ChannelTypesView";
import { orderCategories } from "./categories";

type View = "overview" | "types";

/** The name people see: the registry (spec) name the server sends as display_name, never the plan's own wording with extra words such as "(6 sequences)". The generated model gains the field when Build regenerates the client. */
const nameOf = (r: WorkflowChannelRow) => (r as WorkflowChannelRow & { display_name?: string }).display_name || r.name;

function Overview() {
  const query = useWorkflowChannels();
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [flow, setFlow] = useState("");
  const [owner, setOwner] = useState("");
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError || !query.data) return <LoadFailed error={query.error} title="The channels could not load" />;
  const all = query.data.channels;
  const categories = orderCategories(query.data.categories);
  const counts = Object.fromEntries(categories.map((c) => [c, all.filter((r) => r.category === c).length]));
  const owners = [...new Map(all.filter((r) => r.owner).map((r) => [r.owner!.id, r.owner!.name])).entries()];
  const q = search.trim().toLowerCase();
  const rows = all.filter((r) => (!category || r.category === category) && (!q || nameOf(r).toLowerCase().includes(q)) && (!flow || (flow === "on") === r.new_flow) && (!owner || r.owner?.id === owner));
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <CategoryTabs categories={categories} counts={counts} total={all.length} value={category} onChange={setCategory} />
      <div className="flex flex-wrap items-center gap-2">
        <SearchInput aria-label="Search channels" placeholder="Search channels" value={search} onChange={setSearch} />
        <Select aria-label="New flow" className="w-40" value={flow} onChange={(e) => setFlow(e.target.value)}><option value="">Any flow</option><option value="on">New flow on</option><option value="off">New flow off</option></Select>
        <Select aria-label="Owner" className="w-44" value={owner} onChange={(e) => setOwner(e.target.value)}><option value="">Any owner</option>{owners.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</Select>
        <span className="text-xs text-fg-muted">{rows.length} of {all.length} channels</span>
      </div>
      {rows.length === 0 ? <EmptyState title="No channel matches" description="Change a filter to see more." /> : (
        <ul className="flex max-h-[72vh] flex-col gap-2 overflow-y-auto pr-1" aria-label="Channels">
          {rows.map((r) => <ChannelRow key={r.id} r={r} />)}
        </ul>
      )}
    </div>
  );
}

/** The pill reads NEW-FLOW readiness only: Parked when the channel is parked; Configured today when its channel template is complete (the server's template_ready, the same rule as the slot gate); Needs setup otherwise. */
function setupPill(r: WorkflowChannelRow): { label: string; color: TagColor } {
  if (r.status === "parked") return { label: "Parked", color: "gray" };
  return r.template_ready ? { label: "Configured today", color: "green" } : { label: "Needs setup", color: "amber" };
}

/** Phase from the channel's category in the registry: Content is Phase 1; Organic and AEO, Customer programs, Partners and PR are Phase 2; Events, ABM and Demand gen are Phase 3. */
const PHASE_OF: Record<string, string> = { Content: "Phase 1", "Organic and AEO": "Phase 2", "Customer programs": "Phase 2", "Partners and PR": "Phase 2", Events: "Phase 3", ABM: "Phase 3", "Demand gen": "Phase 3" };

function ChannelRow({ r }: { r: WorkflowChannelRow }) {
  const to = `/marketing/workflows/channels/${r.id}`;
  const pill = setupPill(r);
  return (
    <li className="grid min-w-0 shrink-0 items-center gap-x-3 gap-y-1 overflow-hidden break-words rounded-lg border border-line-subtle bg-surface px-3 py-2.5 transition-colors hover:border-accent hover:bg-accent/5 has-[:focus-visible]:border-accent has-[:focus-visible]:bg-accent/5 md:grid-cols-[minmax(0,2fr)_5.5rem_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.3fr)_7rem]">
      <Link to={to} className="min-w-0 hover:underline"><span className="font-medium">{nameOf(r)}</span><span className="block text-xs text-fg-muted">{r.category ?? "No category"} · {r.motion_name} · feeds {r.feeds.join(", ") || "none"}</span></Link>
      <span className="text-xs"><span className="text-fg-subtle md:hidden">Phase: </span>{PHASE_OF[r.category ?? ""] ?? "Phase 1"}</span>
      <span className="text-xs text-fg-muted">{r.type_label ?? "No type"}</span>
      <span className="text-xs"><span className="text-fg-subtle md:hidden">Owner: </span>{r.owner?.name ?? <span className="text-fg-subtle">No owner</span>}</span>
      <span className="text-xs text-fg-muted">{r.target_label ?? "No output goal"}{r.editable && r.missing ? ` · ${r.missing} to fill in` : ""}</span>
      <span className="flex flex-wrap items-center gap-1.5"><Tag color={pill.color}>{pill.label}</Tag>{r.new_flow ? <Tag color="blue">New flow</Tag> : null}</span>
      <Button asChild size="sm" variant="secondary"><Link to={to}>{r.template_ready ? "Open setup" : "Set up"}</Link></Button>
    </li>
  );
}

function Types() {
  const types = useWorkflowChannelTypes();
  const list = useWorkflowChannels();
  if (types.isPending || list.isPending) return <Skeleton className="h-64 w-full" />;
  if (types.isError || !types.data) return <LoadFailed error={types.error} title="The channel types could not load" />;
  if (list.isError || !list.data) return <LoadFailed error={list.error} title="The channels could not load" />;
  return <ChannelTypesView types={types.data} list={list.data} />;
}

/** Workflows, Channels: all 52 channels (Overview and config) or the 13 channel types, with one two-way switch and dropdown filters. Raghav and the CEO only. Reads only; each row opens its setup page. */
export function WorkflowChannelsPage() {
  const [view, setView] = useState<View>("overview");
  return (
    <Page>
      <PageHeader title="Channels" description="Every channel and how it is set up. The category and type come from the channel list; the owner, approver and status are the plan's own."
        actions={<Segmented label="View" value={view} onChange={setView} options={[{ value: "overview", label: "Overview and config" }, { value: "types", label: "Channel types" }]} />} />
      <div className="min-h-full min-w-0 bg-surface-overlay p-4 md:p-6">{view === "overview" ? <Overview /> : <Types />}</div>
    </Page>
  );
}

export default WorkflowChannelsPage;
