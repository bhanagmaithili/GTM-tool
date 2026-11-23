import { SlidersHorizontal, X } from "lucide-react";
import { useState } from "react";

import { useMarketingChannels } from "@/features/marketing/useChannels";
import type { AccountOptions, AccountSummary, TeamMember } from "@/shared/api/generated/model";
import { channelFilterOptions } from "@/shared/lib/channels";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { Button, Dialog, MultiSelect, Popover, PopoverContent, PopoverTrigger, SearchInput, SelectChip, Toolbar } from "@/shared/ui";
import { termsOf } from "@/features/prospects/searchTerms";
import { ASSIGNED_OPTIONS } from "./assigned";
import { AccountSearchTerms } from "./AccountSearchTerms";
import { INTENT_LABELS, coloured, intentColor, statusColor } from "./labels";
import { ProspectCountFilter } from "./ProspectCountFilter";
import { DesignationFilter } from "@/features/people/DesignationFilter";
import { TagFilter } from "@/features/tags/TagFilter";
import { IndustryFilter } from "./IndustryFilter";
import { OUTREACH_FILTERS, SET_ASIDE_FILTERS } from "./outreach";
import type { AccountListState } from "./useAccountListState";

// Every source by default (Rakesh, 5 Nov); Marketing or Sales narrows it.
const SOURCES = [
  { value: "", label: "Everything" },
  { value: "marketing", label: "Marketing" },
  { value: "sales", label: "Sales" },
];
const RECOTAP = [...coloured(Object.entries(INTENT_LABELS).map(([value, label]) => ({ value, label })), intentColor), { value: "__empty__", label: "Not scored" }];
const FITS = [
  { value: "A", label: "Tier A", color: "green" as const },
  { value: "B", label: "Tier B", color: "blue" as const },
  { value: "C", label: "Tier C", color: "gray" as const },
  { value: "__empty__", label: "No tier yet" },
];
const NO_MOTION = { value: "__empty__", label: "Not set" };
const ABM_TIERS = [{ value: "tier_1", label: "Tier 1" }, { value: "tier_2", label: "Tier 2" }, { value: "tier_3", label: "Tier 3" }, { value: "__empty__", label: "Not on the hunt list" }];
const AGENT_INTENTS = [
  { value: "high", label: "High (6 or more)", color: "red" as const },
  { value: "low", label: "Low (5 or less)", color: "blue" as const },
  { value: "__empty__", label: "Not checked" },
];

interface Props {
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: AccountOptions | undefined;
  summary: AccountSummary | undefined;
  team: TeamMember[] | undefined;
  /** Marketing's channel and source sit in the visible row; fit moves into More. */
  marketing: boolean;
}

const MORE_KEYS = ["disposition", "event", "hq", "intent", "journey", "tier"] as const;
const MORE_LABELS: Record<(typeof MORE_KEYS)[number], string> = { disposition: "Disposition", event: "Event", hq: "HQ", intent: "Recotap", journey: "Journey", tier: "Old fit" };

/** Search and the filters people use every day stay in sight; every applied filter stays visible as a chip. */
export function AccountsToolbar({ state, update, reset, hasFilters, options, summary, team, marketing }: Props) {
  const [search, onSearch] = useSearchDraft(state.q, (q) => update({ q }));
  const [phoneFilters, setPhoneFilters] = useState(false);
  const channels = useMarketingChannels();
  const quiet = options?.quiet_after_days ?? 14;
  const touches = [
    { value: "", label: "Any time" },
    { value: "never", label: "Never touched" },
    { value: "quiet", label: `Quiet ${quiet}+ days` },
    { value: "recent", label: `Touched in ${quiet} days` },
  ];
  const people = [{ value: "__unassigned__", label: "Unassigned" }, ...(team ?? []).map((member) => ({ value: member.id, label: member.name }))];
  // Sourcing 1 has tiered few accounts so far; the filter waits until there's something to filter.
  const showFit = !marketing && Boolean(state.fit.length || (summary?.tier_a ?? 0) + (summary?.tier_b ?? 0));

  const channel = (
    <MultiSelect
      label="Channel"
      options={channelFilterOptions(channels, options?.events)}
      value={state.channel}
      // Channels are marketing's, so picking one from the Sales view widens it to everything.
      onChange={(next) => update({ channel: next, ...(next.length && state.origin === "sales" ? { origin: "" as const } : {}) })}
    />
  );
  const source = <SelectChip label="Source" options={SOURCES} value={state.origin} onChange={(origin) => update({ origin: origin as AccountListState["origin"] })} />;
  const fit = <MultiSelect label="Fit tier" options={FITS} value={state.fit} onChange={(next) => update({ fit: next })} />;

  const visible = (
    <>
      <MultiSelect label="Status" options={[...coloured(options?.statuses, statusColor), { value: "unset", label: "No status" }]} value={state.status} onChange={(status) => update({ status })} />
      <MultiSelect label="Intent" options={AGENT_INTENTS} value={state.agent_intent} onChange={(agent_intent) => update({ agent_intent })} />
      <SelectChip label="Last touch" options={touches} value={state.touched} onChange={(touched) => update({ touched: touched as AccountListState["touched"] })} />
      <TagFilter value={state.tag} onChange={(tag) => update({ tag })} />
      <IndustryFilter value={state.industry_contains} onChange={(industry_contains) => update({ industry_contains })} />
      <DesignationFilter value={state.designation_contains} onChange={(designation_contains) => update({ designation_contains })} />
      <MultiSelect label="AE" options={people} value={state.ae} onChange={(ae) => update({ ae })} />
      <MultiSelect label="SDR" options={people} value={state.sdr} onChange={(sdr) => update({ sdr })} />
      <SelectChip label="Assigned" options={ASSIGNED_OPTIONS} value={state.assigned} onChange={(assigned) => update({ assigned: assigned as AccountListState["assigned"] })} />
      <MultiSelect label="Motion" options={[...(options?.motions ?? []), NO_MOTION]} value={state.motion} onChange={(motion) => update({ motion })} />
      <MultiSelect label="ABM tier" options={ABM_TIERS} value={state.abm_tier} onChange={(abm_tier) => update({ abm_tier })} />
      {showFit ? fit : null}
      {marketing ? (
        <>
          {channel}
          {source}
        </>
      ) : null}
    </>
  );
  const more = (
    <>
      {marketing ? fit : null}
      {!marketing ? channel : null}
      {!marketing ? source : null}
      <ProspectCountFilter value={{ pmin: state.pmin, pmax: state.pmax }} onChange={(range) => update(range)} />
      <SelectChip label="Outreach" options={[{ value: "", label: "Any" }, ...OUTREACH_FILTERS]} value={state.outreach} onChange={(outreach) => update({ outreach: outreach as AccountListState["outreach"] })} />
      <MultiSelect label="HQ" options={[...(options?.continents ?? []), { value: "__empty__", label: "No headquarters" }]} value={state.hq} onChange={(hq) => update({ hq })} />
      <MultiSelect label="Event" options={(options?.events ?? []).map((event) => ({ value: event, label: event }))} value={state.event} onChange={(event) => update({ event })} />
      <SelectChip label="Set aside" options={[{ value: "", label: "Any" }, ...SET_ASIDE_FILTERS]} value={state.set_aside} onChange={(set_aside) => update({ set_aside: set_aside as AccountListState["set_aside"] })} />
      <MultiSelect label="Recotap" options={RECOTAP} value={state.intent} onChange={(intent) => update({ intent })} />
      <MultiSelect label="Journey" options={(options?.journey_stages ?? []).map((stage) => ({ value: stage, label: stage }))} value={state.journey} onChange={(journey) => update({ journey })} />
    </>
  );
  // Whatever is on under More shows in the row too, so nothing applied is ever out of sight. Thin's range is the view's own.
  const chips: { key: string; label: string; clear: Partial<AccountListState> }[] = [
    ...MORE_KEYS.filter((key) => state[key].length).map((key) => ({ key, label: `${MORE_LABELS[key]}: ${state[key].length}`, clear: { [key]: [] } })),
    ...(!marketing && state.channel.length ? [{ key: "channel", label: `Channel: ${state.channel.length}`, clear: { channel: [] } }] : []),
    ...(!marketing && state.origin && state.origin !== "all" ? [{ key: "origin", label: `Source: ${SOURCES.find((option) => option.value === state.origin)?.label ?? state.origin}`, clear: { origin: "" as const } }] : []),
    ...(state.outreach && state.view !== "late" ? [{ key: "outreach", label: `Outreach: ${OUTREACH_FILTERS.find((option) => option.value === state.outreach)?.label}`, clear: { outreach: "" as const } }] : []),
    ...(state.set_aside ? [{ key: "set_aside", label: `Set aside: ${SET_ASIDE_FILTERS.find((option) => option.value === state.set_aside)?.label}`, clear: { set_aside: "" as const } }] : []),
    ...((state.pmin || state.pmax) && state.view !== "thin" ? [{ key: "people", label: `Prospects: ${state.pmin || 0} to ${state.pmax || "any"}`, clear: { pmin: "", pmax: "" } }] : []),
  ];

  return (
    <Toolbar className="gap-y-2" data-tour="accounts-filters">
      <div className="flex w-full flex-col gap-1 sm:w-64">
        <SearchInput
          value={search}
          onChange={onSearch}
          placeholder="Search name, domain, owner, or several accounts: Coupa, Docebo…"
          aria-label="Search accounts"
          onPaste={(event) => {
            // A list pasted one per line would be joined into one word by a single-line box.
            const pasted = event.clipboardData.getData("text");
            if (!/[\r\n]/.test(pasted)) return;
            event.preventDefault();
            onSearch([search, ...termsOf(pasted)].filter(Boolean).join(", "));
          }}
        />
        <AccountSearchTerms value={search} onChange={onSearch} broad={state.broad} onBroad={(broad) => update({ broad })} />
      </div>
      <div className="hidden flex-wrap items-center gap-2 md:flex">
        {visible}
        <Popover>
          <PopoverTrigger asChild>
            <Button size="sm" variant="ghost" data-tour="accounts-more-filters">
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
        <Button key={chip.key} size="sm" variant="secondary" onClick={() => update(chip.clear)} aria-label={`Clear ${chip.label}`}>
          {chip.label} <X />
        </Button>
      ))}
      {state.batch ? (
        <Button size="sm" variant="secondary" onClick={() => update({ batch: "" })} aria-label="Stop showing one import">
          One import <X />
        </Button>
      ) : null}
      {hasFilters ? (
        <Button variant="ghost" size="sm" onClick={reset}>
          Clear
        </Button>
      ) : null}
    </Toolbar>
  );
}
