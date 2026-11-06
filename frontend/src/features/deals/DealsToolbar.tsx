import { ClipboardCheck, Clock, Flame, ListFilter } from "lucide-react";
import { useState } from "react";

import { ENGAGEMENT_STATES } from "@/features/engagement/states";
import { PartnerPipelineFilters } from "@/features/partners/PartnerPipelineFilters";
import type { DealOptions, TeamMember } from "@/shared/api/generated/model";
import { filterOptions } from "@/shared/lib/picklists";
import { usePageWorkspace } from "@/shared/session/workspace";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { Button, MultiSelect, SearchInput, Segmented, Toolbar, type TagColor } from "@/shared/ui";
import { DealViews } from "./DealViews";
import { secondaryCount, type DealListState } from "./useDealListState";

const CLOSE = [
  { value: "overdue", label: "In the past" },
  { value: "this_week", label: "This week" },
  { value: "next_30", label: "Next 30 days" },
  { value: "missing", label: "No date" },
];
const HAS = [
  { value: "has", label: "Has one" },
  { value: "missing", label: "Missing" },
];
const ENGAGEMENT = ENGAGEMENT_STATES.map(({ value, label, color }) => ({ value, label, color }));
const ACTIVITY = [
  { value: "7d", label: "No touch in 7+ days" },
  { value: "14d", label: "No touch in 14+ days" },
  { value: "30d", label: "No touch in 30+ days" },
  { value: "none", label: "Never touched" },
  // The cards' own tags (spec P0, 4 Nov): any one chosen matches, a tag or a window.
  ...ENGAGEMENT_STATES.filter(({ value }) => ["engaged", "gone_quiet", "chasing", "cooling"].includes(value)).map(({ value, label, color }) => ({ value, label, color })),
];

interface Props {
  state: DealListState;
  update: (patch: Partial<DealListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  /** Enter in the search box: open the best match. */
  onOpenSearch: (q: string) => void;
}

/** Scope, search and the filters AEs reach for daily; the rest one click away. */
export function DealsToolbar({ state, update, reset, hasFilters, options, team, onOpenSearch }: Props) {
  const [search, onSearch] = useSearchDraft(state.q, (q) => update({ q }));
  const hidden = secondaryCount(state);
  const [more, setMore] = useState(hidden > 0);
  const people = [{ value: "__unassigned__", label: "Unassigned" }, ...(team ?? []).map((member) => ({ value: member.id, label: member.name }))];
  const stages = (options?.stages ?? []).map((stage) => ({ value: stage.id, label: stage.label, color: stage.color as TagColor }));
  const marketing = [{ value: "__any__", label: "Any marketing lead" }, { value: "__none__", label: "Not a marketing lead" }, { value: "__junk__", label: "Marked junk" }, ...filterOptions(options?.marketing_sources)];
  const partnerPipeline = usePageWorkspace() === "partner";
  const showEvents = state.marketing.includes("events") || state.marketing.includes("__any__") || state.event.length > 0;

  return (
    <Toolbar className="gap-y-2">
      <DealViews state={state} update={update} />
      <Segmented
        label="Whose deals"
        options={[
          { value: "mine", label: "My deals" },
          { value: "all", label: "All deals" },
        ]}
        value={state.mine ? "mine" : "all"}
        onChange={(value) => update({ mine: value === "mine" })}
      />
      <SearchInput
        value={search}
        onChange={onSearch}
        onKeyDown={(event) => {
          if (event.key === "Enter" && search.trim()) onOpenSearch(search.trim());
        }}
        placeholder="Search deal or account…"
        className="w-full sm:w-60"
        aria-label="Search deals"
      />
      <MultiSelect label="Stage" options={stages} value={state.stage} onChange={(stage) => update({ stage })} />
      <MultiSelect label="AE" options={people} value={state.owner} onChange={(owner) => update({ owner })} />
      <MultiSelect label="Priority" options={[...filterOptions(options?.priorities), { value: "unassigned", label: "Not set" }]} value={state.priority} onChange={(priority) => update({ priority })} />
      <MultiSelect label="Engagement" options={ENGAGEMENT} value={state.engagement} onChange={(engagement) => update({ engagement })} />
      <MultiSelect label="Date of meeting" options={CLOSE} value={state.close} onChange={(close) => update({ close })} />
      {partnerPipeline ? <PartnerPipelineFilters value={state} onChange={update} /> : null}
      {more ? (
        <>
          <MultiSelect label="SDR" options={people} value={state.sdr} onChange={(sdr) => update({ sdr })} />
          <MultiSelect
            label="Geography"
            options={[...filterOptions(options?.geographies), { value: "unassigned", label: "Not set" }]}
            value={state.geography}
            onChange={(geography) => update({ geography })}
          />
          <MultiSelect label="Source" options={[...filterOptions(options?.sources), { value: "unknown", label: "Unknown" }]} value={state.source} onChange={(source) => update({ source })} />
          <MultiSelect label="Marketing" options={marketing} value={state.marketing} onChange={(value) => update({ marketing: value, ...(value.length ? {} : { event: [] }) })} />
          {showEvents ? (
            <MultiSelect label="Event" options={(options?.events ?? []).map((event) => ({ value: event, label: event }))} value={state.event} onChange={(event) => update({ event })} />
          ) : null}
          {/* Tags aren't typed any more, so this only shows for an old link or saved view that still filters on one. */}
          {state.tag.length ? <MultiSelect label="Tags" options={(options?.tags ?? []).map((tag) => ({ value: tag, label: tag }))} value={state.tag} onChange={(tag) => update({ tag })} /> : null}
          <MultiSelect label="Next step" options={HAS} value={state.next_step} onChange={(next_step) => update({ next_step })} />
          <MultiSelect label="Activity" options={ACTIVITY} value={state.activity} onChange={(activity) => update({ activity })} />
          <MultiSelect label="Contacts" options={HAS} value={state.contacts} onChange={(contacts) => update({ contacts })} />
          <Button variant={state.name_mismatch ? "secondary" : "ghost"} size="sm" aria-pressed={state.name_mismatch} onClick={() => update({ name_mismatch: !state.name_mismatch })}>
            Name doesn't match account
          </Button>
        </>
      ) : null}
      <Button variant={state.high_intent ? "secondary" : "ghost"} size="sm" aria-pressed={state.high_intent} onClick={() => update({ high_intent: !state.high_intent })}>
        <Flame /> High intent only
      </Button>
      <Button variant={state.meddpicc_pending ? "secondary" : "ghost"} size="sm" aria-pressed={state.meddpicc_pending} data-tour="filter-meddpicc-pending" onClick={() => update({ meddpicc_pending: !state.meddpicc_pending })}>
        <ClipboardCheck /> MEDDPICC pending
      </Button>
      <Button variant={state.waiting_on_head_of_sales ? "secondary" : "ghost"} size="sm" aria-pressed={state.waiting_on_head_of_sales} onClick={() => update({ waiting_on_head_of_sales: !state.waiting_on_head_of_sales })}>
        <Clock /> Waiting on Head of Sales
      </Button>
      <Button variant="ghost" size="sm" aria-expanded={more} onClick={() => setMore(!more)}>
        <ListFilter /> {more ? "Fewer filters" : hidden ? `More filters · ${hidden}` : "More filters"}
      </Button>
      {hasFilters ? (
        <Button variant="ghost" size="sm" onClick={reset}>
          Clear
        </Button>
      ) : null}
    </Toolbar>
  );
}
