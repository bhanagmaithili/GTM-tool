import { useState } from "react";
import { Link } from "react-router-dom";

import { useWorkflowChannels, useWorkflowChannelTypes } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import type { WorkflowChannelRow } from "@/shared/api/generated/model";
import { EmptyState, Page, PageHeader, Segmented, SearchInput, Select, Skeleton, Tag, type TagColor } from "@/shared/ui";
import { LoadFailed } from "../NoAccess";
import { CategoryTabs } from "./CategoryTabs";
import { ChannelTypesView } from "./ChannelTypesView";
import { orderCategories } from "./categories";

type View = "overview" | "types";
const STATUS_COLOR: Record<string, TagColor> = { active: "green", paused: "amber", draft: "gray", parked: "gray" };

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
  const rows = all.filter((r) => (!category || r.category === category) && (!q || r.name.toLowerCase().includes(q)) && (!flow || (flow === "on") === r.new_flow) && (!owner || r.owner?.id === owner));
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

function ChannelRow({ r }: { r: WorkflowChannelRow }) {
  return (
    <li className="min-w-0 shrink-0 overflow-hidden rounded-lg border border-line-subtle bg-surface">
      <Link to={`/marketing/workflows/channels/${r.id}`} className="grid min-w-0 gap-x-3 gap-y-1 break-words px-3 py-2.5 hover:bg-surface-overlay md:grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))_9.5rem]">
        <span className="min-w-0"><span className="font-medium">{r.name}</span><span className="block text-xs text-fg-muted">{r.category ?? "No category"} · {r.motion_name}</span></span>
        <span className="text-xs text-fg-muted">{r.type_label ?? "No type"}{r.editable ? "" : " · later phase"}</span>
        <span className="text-xs text-fg-muted">Feeds {r.feeds.join(", ") || "none"}</span>
        <span className="text-xs">{r.owner?.name ?? <span className="text-fg-subtle">No owner</span>}</span>
        <span className="text-xs text-fg-muted">{r.target_label ?? "No output goal"}{r.editable && r.missing ? ` · ${r.missing} to fill in` : ""}</span>
        <span className="flex flex-wrap items-center gap-1.5"><Tag color={STATUS_COLOR[r.status] ?? "gray"}>{r.status_label}</Tag>{r.new_flow ? <Tag color="blue">New flow</Tag> : null}</span>
      </Link>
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
