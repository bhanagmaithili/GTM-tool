import { X } from "lucide-react";

import type { AccountOptions, TeamMember } from "@/shared/api/generated/model";
import { channelFilterOptions } from "@/shared/lib/channels";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { Button, MultiSelect, SearchInput, Segmented, SelectChip, Toolbar } from "@/shared/ui";
import { useMarketingChannels } from "@/features/marketing/useChannels";
import { INTENT_LABELS, coloured, dispositionColor, intentColor, laneColor, statusColor, tierColor, verdictColor } from "./labels";
import { ProspectCountFilter } from "./ProspectCountFilter";
import type { AccountListState } from "./useAccountListState";

const SOURCES = [
  { value: "", label: "Sales" },
  { value: "marketing", label: "Marketing" },
  { value: "all", label: "Everything" },
];

interface Props {
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
}

const RESEARCH = [
  { value: "", label: "Any" },
  { value: "true", label: "Researched" },
  { value: "false", label: "Not yet" },
];

const INTENTS = [...coloured(Object.entries(INTENT_LABELS).map(([value, label]) => ({ value, label })), intentColor), { value: "__empty__", label: "Not scored" }];

/** Scope, search and filters: always visible, so reps never hunt for them. */
export function AccountsToolbar({ state, update, reset, hasFilters, options, team }: Props) {
  const [search, onSearch] = useSearchDraft(state.q, (q) => update({ q }));
  const channels = useMarketingChannels();
  const quiet = options?.quiet_after_days ?? 14;
  const touches = [
    { value: "", label: "Any time" },
    { value: "never", label: "Never touched" },
    { value: "quiet", label: `Quiet ${quiet}+ days` },
    { value: "recent", label: `Touched in ${quiet} days` },
  ];

  const people = [{ value: "__unassigned__", label: "Unassigned" }, ...(team ?? []).map((member) => ({ value: member.id, label: member.name }))];

  return (
    <Toolbar className="gap-y-2">
      <Segmented
        label="Whose accounts"
        options={[
          { value: "mine", label: "My accounts" },
          { value: "all", label: "All accounts" },
        ]}
        value={state.mine ? "mine" : "all"}
        onChange={(value) => update({ mine: value === "mine" })}
      />
      <SearchInput value={search} onChange={onSearch} placeholder="Search name, domain, industry, owner…" className="w-full sm:w-64" aria-label="Search accounts" />
      <MultiSelect label="Status" options={[...coloured(options?.statuses, statusColor), { value: "unset", label: "No status" }]} value={state.status} onChange={(status) => update({ status })} />
      <MultiSelect label="ICP fit" options={coloured(options?.tiers, tierColor)} value={state.tier} onChange={(tier) => update({ tier })} />
      <MultiSelect label="Intent" options={INTENTS} value={state.intent} onChange={(intent) => update({ intent })} />
      <SelectChip label="Last touch" options={touches} value={state.touched} onChange={(touched) => update({ touched: touched as AccountListState["touched"] })} />
      <MultiSelect label="AE" options={people} value={state.ae} onChange={(ae) => update({ ae })} />
      <MultiSelect label="SDR" options={people} value={state.sdr} onChange={(sdr) => update({ sdr })} />
      <MultiSelect
        label="Disposition"
        options={[{ value: "__empty__", label: "Unreviewed" }, ...coloured(options?.dispositions, dispositionColor)]}
        value={state.disposition}
        onChange={(disposition) => update({ disposition })}
      />
      <MultiSelect
        label="Lane"
        options={[{ value: "__empty__", label: "Auto / unset" }, ...coloured(options?.lanes, laneColor)]}
        value={state.lane}
        onChange={(lane) => update({ lane })}
      />
      <MultiSelect label="Event" options={(options?.events ?? []).map((event) => ({ value: event, label: event }))} value={state.event} onChange={(event) => update({ event })} />
      <MultiSelect
        label="Verdict"
        options={[...coloured(options?.verdicts, verdictColor), { value: "__empty__", label: "No verdict" }]}
        value={state.verdict}
        onChange={(verdict) => update({ verdict })}
      />
      <SelectChip label="AI research" options={RESEARCH} value={state.researched} onChange={(researched) => update({ researched: researched as AccountListState["researched"] })} />
      <ProspectCountFilter value={{ pmin: state.pmin, pmax: state.pmax }} onChange={(range) => update(range)} />
      <MultiSelect label="HQ" options={[...(options?.continents ?? []), { value: "__empty__", label: "No headquarters" }]} value={state.hq} onChange={(hq) => update({ hq })} />
      <SelectChip label="Source" options={SOURCES} value={state.origin} onChange={(origin) => update({ origin: origin as AccountListState["origin"] })} />
      <MultiSelect
        label="Channel"
        options={channelFilterOptions(channels, options?.events)}
        value={state.channel}
        // Channels are marketing's, so picking one from the Sales view widens it to everything.
        onChange={(channel) => update({ channel, ...(channel.length && !state.origin ? { origin: "all" } : {}) })}
      />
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
