import { ListFilter } from "lucide-react";
import { useState } from "react";

import type { ProspectOptions, TeamMember } from "@/shared/api/generated/model";
import { channelFilterOptions } from "@/shared/lib/channels";
import { filterOptions } from "@/shared/lib/picklists";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { Button, MultiSelect, SearchInput, Segmented, SelectChip, Toolbar } from "@/shared/ui";
import { useMarketingChannels } from "@/features/marketing/useChannels";
import { BUYING_ROLES, PROSPECT_STATES } from "./agentFields";
import { secondaryCount, type ProspectListState } from "./useProspectListState";

const FOLLOWUPS = [
  { value: "", label: "Any" },
  { value: "today", label: "Due today" },
  { value: "overdue", label: "Overdue" },
  { value: "week", label: "Next 7 days" },
];

const CALLS = [
  { value: "", label: "Any" },
  { value: "never", label: "Never called" },
  { value: "3plus", label: "3 or more" },
];

const SOURCES = [
  { value: "", label: "Sales" },
  { value: "marketing", label: "Marketing" },
  { value: "all", label: "Everything" },
];

const EMAIL_STATES = [
  { value: "has_email", label: "Has email" },
  { value: "missing_email", label: "Missing email" },
  { value: "sendable", label: "Campaigns can email" },
  { value: "do_not_send", label: "Do not send" },
];

const ROLES = [...BUYING_ROLES.map(({ value, label }) => ({ value, label })), { value: "none", label: "No role yet" }];
const PROSPECTING = [...PROSPECT_STATES, { value: "do_not_contact", label: "Do not contact" }, { value: "none", label: "Not prospected yet" }];

interface Props {
  state: ProspectListState;
  update: (patch: Partial<ProspectListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: ProspectOptions | undefined;
  team: TeamMember[] | undefined;
}

/** Scope, search and the filters reps use every day; the rest one click away. */
export function ProspectsToolbar({ state, update, reset, hasFilters, options, team }: Props) {
  const [search, onSearch] = useSearchDraft(state.q, (q) => update({ q }));
  const hidden = secondaryCount(state);
  const [more, setMore] = useState(hidden > 0);
  const channels = useMarketingChannels();
  const people = [{ value: "__unassigned__", label: "Unassigned" }, ...(team ?? []).map((member) => ({ value: member.id, label: member.name }))];

  return (
    <Toolbar className="gap-y-2">
      <Segmented
        label="Whose prospects"
        options={[
          { value: "mine", label: "My prospects" },
          { value: "all", label: "All prospects" },
        ]}
        value={state.mine ? "mine" : "all"}
        onChange={(value) => update({ mine: value === "mine" })}
      />
      <SearchInput value={search} onChange={onSearch} placeholder="Search name, email, title, account…" className="w-full sm:w-64" aria-label="Search prospects" />
      <MultiSelect label="Status" options={[...filterOptions(options?.statuses), { value: "unset", label: "No status" }]} value={state.status} onChange={(status) => update({ status })} />
      <MultiSelect label="Buying role" options={ROLES} value={state.role} onChange={(role) => update({ role })} />
      <MultiSelect
        label="Last call"
        options={[{ value: "unreviewed", label: "Not called yet" }, ...filterOptions(options?.call_outcomes)]}
        value={state.call}
        onChange={(call) => update({ call })}
      />
      <SelectChip label="Follow-up" options={FOLLOWUPS} value={state.followup} onChange={(followup) => update({ followup: followup as ProspectListState["followup"] })} />
      <MultiSelect label="AE" options={people} value={state.ae} onChange={(ae) => update({ ae })} />
      <MultiSelect label="SDR" options={people} value={state.sdr} onChange={(sdr) => update({ sdr })} />
      {more ? (
        <>
          <MultiSelect
            label="Account status"
            options={[...filterOptions(options?.account_statuses), { value: "none", label: "No status" }]}
            value={state.account_status}
            onChange={(account_status) => update({ account_status })}
          />
          <MultiSelect label="Prospecting" options={PROSPECTING} value={state.prospect_status} onChange={(prospect_status) => update({ prospect_status })} />
          <MultiSelect label="Sequence" options={filterOptions(options?.sequence_statuses)} value={state.sequence} onChange={(sequence) => update({ sequence })} />
          <MultiSelect
            label="LinkedIn"
            options={[{ value: "not_contacted", label: "Not contacted" }, ...filterOptions(options?.linkedin_statuses)]}
            value={state.linkedin}
            onChange={(linkedin) => update({ linkedin })}
          />
          <MultiSelect label="Email" options={EMAIL_STATES} value={state.email} onChange={(email) => update({ email })} />
          <MultiSelect
            label="Event"
            options={[{ value: "__empty__", label: "No event" }, ...(options?.events ?? []).map((event) => ({ value: event, label: event }))]}
            value={state.event}
            onChange={(event) => update({ event })}
          />
          <SelectChip label="Calls" options={CALLS} value={state.calls} onChange={(calls) => update({ calls: calls as ProspectListState["calls"] })} />
          <SelectChip label="Source" options={SOURCES} value={state.origin} onChange={(origin) => update({ origin: origin as ProspectListState["origin"] })} />
          <MultiSelect
            label="Channel"
            options={channelFilterOptions(channels, options?.events)}
            value={state.channel}
            // Channels are marketing's, so picking one from the Sales view widens it to everything.
            onChange={(channel) => update({ channel, ...(channel.length && !state.origin ? { origin: "all" } : {}) })}
          />
        </>
      ) : null}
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
