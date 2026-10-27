import { ArrowUpDown, Check } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { AccountOptions, ListAccountsSort, TeamMember } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, MultiSelect, SearchInput, Segmented, SelectChip, Toolbar } from "@/shared/ui";
import { coloured, dispositionColor, laneColor, statusColor, tierColor } from "./labels";
import type { AccountListState } from "./useAccountListState";

const SORTS: { value: ListAccountsSort; label: string }[] = [
  { value: "recent", label: "Newest first" },
  { value: "updated", label: "Recently updated" },
  { value: "icp_desc", label: "Best ICP fit first" },
  { value: "name_asc", label: "Name A → Z" },
  { value: "name_desc", label: "Name Z → A" },
  { value: "unenriched_first", label: "Not enriched first" },
  { value: "enriched_first", label: "Enriched first" },
];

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

/** How the list is ordered; it sits on the counts line, right-aligned. */
export function SortMenu({ value, onChange }: { value: ListAccountsSort; onChange: (sort: ListAccountsSort) => void }) {
  const label = SORTS.find((sort) => sort.value === value)?.label ?? "Sort";
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="sm">
          <ArrowUpDown /> {label}
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>Sort by</MenuLabel>
        {SORTS.map((sort) => (
          <MenuItem key={sort.value} onSelect={() => onChange(sort.value)}>
            <Check className={sort.value === value ? "" : "invisible"} />
            {sort.label}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}

/** Scope, search and filters: always visible, so reps never hunt for them. */
export function AccountsToolbar({ state, update, reset, hasFilters, options, team }: Props) {
  const [search, setSearch] = useState(state.q);
  const latestUpdate = useRef(update);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    latestUpdate.current = update;
  }, [update]);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  // Follow the URL when it changes elsewhere (back button, Clear), without
  // trimming what's being typed.
  useEffect(() => setSearch((current) => (current.trim() === state.q ? current : state.q)), [state.q]);

  const onSearch = (value: string) => {
    setSearch(value);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => latestUpdate.current({ q: value.trim() }), 250);
  };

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
      <SelectChip label="Source" options={SOURCES} value={state.origin} onChange={(origin) => update({ origin: origin as AccountListState["origin"] })} />
      {hasFilters ? (
        <Button variant="ghost" size="sm" onClick={reset}>
          Clear
        </Button>
      ) : null}
    </Toolbar>
  );
}
