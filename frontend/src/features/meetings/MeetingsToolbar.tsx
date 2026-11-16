import { ListFilter } from "lucide-react";
import { useState } from "react";

import type { MeetingOptions, TeamMember } from "@/shared/api/generated/model";
import { filterOptions } from "@/shared/lib/picklists";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { TierSegmentFilter } from "@/features/accounts/TierSegmentFilter";
import { Button, MultiSelect, SearchInput, Segmented, SelectChip, Toolbar } from "@/shared/ui";
import type { HiddenFilter, InternalFilter, MeetingListState, PrepFilter } from "./useMeetingListState";

const PREP = [
  { value: "", label: "Any prep" },
  { value: "ready", label: "Brief ready" },
  { value: "missing", label: "No brief yet" },
  { value: "review", label: "No account or deal" },
];
const INTERNAL = [
  { value: "exclude", label: "Client meetings" },
  { value: "include", label: "Client and internal" },
  { value: "only", label: "Internal only" },
];
// What's left out of the work can still be found here: meetings with no account yet, and calls that aren't sales.
const HIDDEN = [
  { value: "exclude", label: "Sales meetings" },
  { value: "needs_account", label: "Needs an account" },
  { value: "only", label: "Customer, internal and ignored" },
];
// Where meetings come from. Nothing creates Fireflies meetings (its webhook logs transcripts as activities), so it
// isn't offered; the meeting page still labels a row that says Fireflies.
const SOURCES = [
  { value: "google_calendar", label: "Google Calendar" },
  { value: "tldv", label: "tl;dv" },
  { value: "manual", label: "Added by hand" },
];

interface Props {
  state: MeetingListState;
  update: (patch: Partial<MeetingListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: MeetingOptions | undefined;
  team: TeamMember[] | undefined;
}

/** Whose meetings, search, and the filters reps reach for; the rest one click away. */
export function MeetingsToolbar({ state, update, reset, hasFilters, options, team }: Props) {
  const [search, onSearch] = useSearchDraft(state.q, (q) => update({ q }));
  const hidden = state.source.length + (state.internal === "exclude" ? 0 : 1);
  const [more, setMore] = useState(hidden > 0);
  const levels = [...filterOptions(options?.call_levels), { value: "none", label: "Not set" }];
  const people = [{ value: "", label: "Everyone" }, { value: "unassigned", label: "Unassigned" }, ...(team ?? []).map((member) => ({ value: member.id, label: member.name }))];

  return (
    <Toolbar className="gap-y-2">
      <Segmented
        label="Whose meetings"
        options={[
          { value: "mine", label: "My meetings" },
          { value: "team", label: "Team" },
        ]}
        value={state.scope}
        onChange={(scope) => update({ scope })}
      />
      <SearchInput value={search} onChange={onSearch} placeholder="Search title, account or attendee…" className="w-full sm:w-64" aria-label="Search meetings" />
      {state.scope === "team" ? <SelectChip label="Rep" options={people} value={state.rep} onChange={(rep) => update({ rep })} /> : null}
      <MultiSelect label="Type" options={filterOptions(options?.types)} value={state.type} onChange={(type) => update({ type })} />
      <MultiSelect label="Call level" options={levels} value={state.level} onChange={(level) => update({ level })} />
      <TierSegmentFilter value={{ abm_tier: state.abm_tier, segment: state.segment }} onChange={update} />
      <SelectChip label="Prep" options={PREP} value={state.prep} onChange={(prep) => update({ prep: prep as PrepFilter })} />
      <SelectChip label="Showing" options={HIDDEN} value={state.hidden} onChange={(hidden) => update({ hidden: hidden as HiddenFilter })} />
      {more ? (
        <>
          <SelectChip label="Meetings" options={INTERNAL} value={state.internal} onChange={(internal) => update({ internal: internal as InternalFilter })} />
          <MultiSelect label="Source" options={SOURCES} value={state.source} onChange={(source) => update({ source })} />
        </>
      ) : (
        <Button size="sm" variant="ghost" onClick={() => setMore(true)}>
          <ListFilter /> More filters
        </Button>
      )}
      {hasFilters ? (
        <Button size="sm" variant="ghost" onClick={reset}>
          Clear filters
        </Button>
      ) : null}
    </Toolbar>
  );
}
