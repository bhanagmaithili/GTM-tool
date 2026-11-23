import { SlidersHorizontal, X } from "lucide-react";
import { useState } from "react";

import type { ProspectOptions, TeamMember, ZoneCount } from "@/shared/api/generated/model";
import { channelFilterOptions } from "@/shared/lib/channels";
import { filterOptions } from "@/shared/lib/picklists";
import { SearchTerms } from "./SearchTerms";
import { termsOf } from "./searchTerms";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { requestWorkspace } from "@/shared/session/workspace";
import { ASSIGNED_OPTIONS } from "@/features/accounts/assigned";
import { Button, Dialog, MultiSelect, Popover, PopoverContent, PopoverTrigger, SearchInput, SelectChip, Toolbar } from "@/shared/ui";
import { useMarketingChannels } from "@/features/marketing/useChannels";
import { DesignationFilter } from "@/features/people/DesignationFilter";
import { TagFilter } from "@/features/tags/TagFilter";
import { BUYING_ROLES, PROSPECT_STATES } from "./agentFields";
import type { ProspectListState } from "./useProspectListState";
import type { View } from "./views";

const FOLLOWUPS = [
  { value: "", label: "Any" },
  { value: "today", label: "Due today" },
  { value: "overdue", label: "Overdue" },
  { value: "week", label: "Next 7 days" },
];
const CALLS = [
  { value: "", label: "Any" },
  { value: "never", label: "Never called by anyone" },
  { value: "not_since_sdr", label: "Not since this SDR" },
  { value: "3plus", label: "3 or more" },
];
// Sales is the default list: everyone but marketing leads, and the marketing leads someone's been assigned.
const ORIGINS = [
  { value: "", label: "Sales" },
  { value: "marketing", label: "Marketing" },
  { value: "all", label: "All" },
];
const PHONES = [
  { value: "", label: "Any" },
  { value: "has", label: "Has a phone" },
  { value: "missing", label: "No usable phone" },
];
const EMAIL_STATES = [
  { value: "has_email", label: "Has email" },
  { value: "missing_email", label: "Missing email" },
  { value: "sendable", label: "Campaigns can email" },
  { value: "elsewhere", label: "May have left" },
  { value: "do_not_send", label: "Do not send" },
];
// Retiring with Instantly. These never hold anyone any more, so they aren't offered.
const EMPTY_SEQUENCE_STATUSES = new Set(["queued_instantly", "no_response", "meeting_completed", "unsubscribed", "completed", "closed"]);
const ROLES = [...BUYING_ROLES.map(({ value, label }) => ({ value, label })), { value: "none", label: "No role yet" }];
// Nothing ever writes Suppressed: a rejected person is suppressed for a while, and still reads Rejected.
const NOT_SET = { value: "__empty__", label: "Not set" };
const SALES_MOTIONS = [{ value: "M1", label: "M1 Enterprise" }, { value: "M2", label: "M2 Mid-market & SMB" }, { value: "M4", label: "M4 Support automation" }, NOT_SET];
const PARTNER_MOTIONS = [{ value: "M3", label: "M3 SI partners" }, { value: "M5", label: "M5 Partners" }, NOT_SET];
const PROSPECTING = [...PROSPECT_STATES.filter((state) => state.value !== "suppressed"), { value: "do_not_contact", label: "Do not contact" }, { value: "none", label: "Not prospected yet" }];

type MoreKey = "account_status" | "account_motion" | "prospect_status" | "email" | "phone" | "followup" | "calls" | "linkedin" | "event" | "sequence" | "channel" | "call";
const MORE_LABELS: Record<MoreKey, string> = { account_status: "Account status", account_motion: "Account motion", prospect_status: "Prospecting", email: "Email", phone: "Phone", followup: "Follow-up", calls: "Calls", linkedin: "LinkedIn", event: "Event", sequence: "Old sequence status",  channel: "Channel", call: "Last call" };

interface Props {
  state: ProspectListState;
  update: (patch: Partial<ProspectListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: ProspectOptions | undefined;
  team: TeamMember[] | undefined;
  /** Marketing's channel and source sit in the visible row; last call moves into More. */
  marketing: boolean;
  /** Filters the view itself set aren't repeated as chips. */
  view: View | undefined;
  /** How many people are in each time zone group, given the other filters. */
  zones?: ZoneCount[];
}

/** Search and the filters people use every day stay in sight; every applied filter stays visible as a chip. */
export function ProspectsToolbar({ state, update, reset, hasFilters, options, team, marketing, view, zones }: Props) {
  const [search, onSearch] = useSearchDraft(state.q, (q) => update({ q }));
  const [phoneFilters, setPhoneFilters] = useState(false);
  const inPartnerships = requestWorkspace() === "partner";
  const channels = useMarketingChannels();
  const people = [{ value: "__unassigned__", label: "Unassigned" }, ...(team ?? []).map((member) => ({ value: member.id, label: member.name }))];

  const channel = (
    <MultiSelect
      label="Channel"
      options={channelFilterOptions(channels, options?.events)}
      value={state.channel}
      // Channels are marketing's, so picking one from the Sales view moves to Marketing, where all of that channel's people are.
      onChange={(next) => update({ channel: next, ...(next.length && !state.origin ? { origin: "marketing" } : {}) })}
    />
  );
  const event = (
    <MultiSelect
      label="Event"
      options={[{ value: "__empty__", label: "No event" }, ...(options?.events ?? []).map((name) => ({ value: name, label: name }))]}
      value={state.event}
      // The same for an event: "No event" is about the list you're on, so it stays.
      onChange={(next) => update({ event: next, ...(next.some((name) => name !== "__empty__") && !state.origin ? { origin: "marketing" } : {}) })}
    />
  );
  const origin = (
    <span data-tour="prospects-origin" className="inline-flex">
      <SelectChip label="Origin" options={ORIGINS} value={state.origin} onChange={(next) => update({ origin: next as ProspectListState["origin"] })} />
    </span>
  );
  const zone = (
    <>
      <MultiSelect label="Time zone" options={(zones ?? []).map((group) => ({ value: group.region, label: `${group.label} (${group.count})` }))} value={state.zone} onChange={(next) => update({ zone: next })} />
      <Button size="sm" variant={state.working_now ? "secondary" : "ghost"} aria-pressed={state.working_now} onClick={() => update({ working_now: !state.working_now })}>
        Working hours now
      </Button>
      <Button size="sm" variant={state.zone.join() === "unknown" ? "secondary" : "ghost"} aria-pressed={state.zone.join() === "unknown"} onClick={() => update({ zone: state.zone.join() === "unknown" ? [] : ["unknown"] })}>
        Unknown time zone
      </Button>
    </>
  );
  // Marketing's second level: the channel or event, beside Origin once it's on Marketing or All.
  const second = marketing || Boolean(state.origin);
  const lastCall = <MultiSelect label="Last call" options={filterOptions(options?.call_outcomes)} value={state.call} onChange={(call) => update({ call })} />;

  const visible = (
    <>
      <MultiSelect label="Status" options={[...filterOptions(options?.statuses), { value: "unset", label: "No status" }]} value={state.status} onChange={(status) => update({ status })} />
      <MultiSelect label="Buying role" options={ROLES} value={state.role} onChange={(role) => update({ role })} />
      {marketing ? null : lastCall}
      <TagFilter value={state.tag} onChange={(tag) => update({ tag })} />
      <DesignationFilter value={state.designation_contains} onChange={(designation_contains) => update({ designation_contains })} />
      <MultiSelect label="AE" options={people} value={state.ae} onChange={(ae) => update({ ae })} />
      <MultiSelect label="SDR" options={people} value={state.sdr} onChange={(sdr) => update({ sdr })} />
      {origin}
      {zone}
      {second ? (
        <>
          {channel}
          {event}
        </>
      ) : null}
    </>
  );
  const more = (
    <>
      {marketing ? lastCall : null}
      <MultiSelect label="Account status" options={[...filterOptions(options?.account_statuses), { value: "none", label: "No status" }]} value={state.account_status} onChange={(account_status) => update({ account_status })} />
      <MultiSelect label="Account motion" options={inPartnerships ? PARTNER_MOTIONS : SALES_MOTIONS} value={state.account_motion} onChange={(account_motion) => update({ account_motion })} />
      <MultiSelect label="Prospecting" options={PROSPECTING} value={state.prospect_status} onChange={(prospect_status) => update({ prospect_status })} />
      <MultiSelect label="Email" options={EMAIL_STATES} value={state.email} onChange={(email) => update({ email })} />
      <SelectChip label="Phone" options={PHONES} value={state.phone} onChange={(phone) => update({ phone: phone as ProspectListState["phone"] })} />
      <SelectChip label="Follow-up" options={FOLLOWUPS} value={state.followup} onChange={(followup) => update({ followup: followup as ProspectListState["followup"] })} />
      {inPartnerships ? null : <SelectChip label="Assigned" options={ASSIGNED_OPTIONS} value={state.assigned} onChange={(assigned) => update({ assigned: assigned as ProspectListState["assigned"] })} />}
      <SelectChip label="Calls" options={CALLS} value={state.calls} onChange={(calls) => update({ calls: calls as ProspectListState["calls"] })} />
      <MultiSelect label="LinkedIn" options={[{ value: "not_contacted", label: "Not contacted" }, ...filterOptions(options?.linkedin_statuses)]} value={state.linkedin} onChange={(linkedin) => update({ linkedin })} />
      {second ? null : event}
      <MultiSelect label="Old sequence status" options={filterOptions(options?.sequence_statuses).filter((option) => !EMPTY_SEQUENCE_STATUSES.has(option.value))} value={state.sequence} onChange={(sequence) => update({ sequence })} />
      {second ? null : channel}
    </>
  );
  // Whatever is on under More shows in the row too, so nothing applied is ever out of sight.
  const owned = new Set(Object.keys(view?.patch ?? {}));
  const keys: MoreKey[] = ["account_status", "account_motion", "prospect_status", "email", "phone", "followup", "calls", "linkedin", ...(second ? [] : (["event", "channel"] as const)), "sequence", ...(marketing ? (["call"] as const) : [])];
  const chips = keys
    .filter((key) => !owned.has(key) && (Array.isArray(state[key]) ? (state[key] as string[]).length : state[key]))
    .map((key) => ({ key, label: Array.isArray(state[key]) ? `${MORE_LABELS[key]}: ${(state[key] as string[]).length}` : MORE_LABELS[key], clear: { [key]: Array.isArray(state[key]) ? [] : "" } as Partial<ProspectListState> }));

  return (
    <Toolbar className="gap-y-2" data-tour="prospects-filters">
      <div className="flex w-full flex-col gap-1 sm:w-96">
        <SearchInput
          value={search}
          onChange={onSearch}
          placeholder="Search name, email, title, or several accounts: Coupa, Docebo…"
          aria-label="Search prospects"
          onPaste={(event) => {
            // A list pasted one per line would be joined into one word by a single-line box.
            const pasted = event.clipboardData.getData("text");
            if (!/[\r\n]/.test(pasted)) return;
            event.preventDefault();
            onSearch([search, ...termsOf(pasted)].filter(Boolean).join(", "));
          }}
        />
        <SearchTerms value={search} onChange={onSearch} broad={state.broad} onBroad={(broad) => update({ broad })} />
      </div>
      <div className="hidden flex-wrap items-center gap-2 md:flex">
        {visible}
        <Popover>
          <PopoverTrigger asChild>
            <Button size="sm" variant="ghost" data-tour="prospects-more-filters">
              More{chips.length ? ` (${chips.length})` : ""}
            </Button>
          </PopoverTrigger>
          <PopoverContent className="flex w-80 flex-wrap gap-2">{more}</PopoverContent>
        </Popover>
      </div>
      <Button size="sm" className="md:hidden" onClick={() => setPhoneFilters(true)}>
        <SlidersHorizontal /> Filters{hasFilters ? " (on)" : ""}
      </Button>
      {phoneFilters ? (
        <Dialog open side="right" onOpenChange={setPhoneFilters} title="Filters" footer={<Button onClick={() => setPhoneFilters(false)}>Done</Button>}>
          <div className="flex flex-wrap gap-2">
            {visible}
            {more}
          </div>
        </Dialog>
      ) : null}
      {chips.map((chip) => (
        <Button key={chip.key} size="sm" variant="secondary" className="max-md:hidden" onClick={() => update(chip.clear)} aria-label={`Clear ${chip.label}`}>
          {chip.label} <X />
        </Button>
      ))}
      {hasFilters ? (
        <Button variant="ghost" size="sm" onClick={reset}>
          Clear
        </Button>
      ) : null}
    </Toolbar>
  );
}
