import { Search, X } from "lucide-react";
import { useEffect, useState } from "react";

import type { AccountOptions, ListAccountsSort, TeamMember } from "@/shared/api/generated/model";
import { Button, Input, MultiSelect, Select } from "@/shared/ui";
import type { AccountListState } from "./useAccountListState";

const SORTS: { value: ListAccountsSort; label: string }[] = [
  { value: "recent", label: "Newest first" },
  { value: "updated", label: "Recently updated" },
  { value: "icp_desc", label: "ICP score, high to low" },
  { value: "name_asc", label: "Name A → Z" },
  { value: "name_desc", label: "Name Z → A" },
  { value: "enriched_first", label: "Enriched first" },
  { value: "unenriched_first", label: "Needs enrichment first" },
];

interface Props {
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
  reset: () => void;
  hasFilters: boolean;
  options: AccountOptions | undefined;
  team: TeamMember[] | undefined;
}

export function AccountFilters({ state, update, reset, hasFilters, options, team }: Props) {
  const [search, setSearch] = useState(state.q);

  useEffect(() => setSearch(state.q), [state.q]);
  useEffect(() => {
    if (search === state.q) return;
    const timer = window.setTimeout(() => update({ q: search.trim() }), 250);
    return () => window.clearTimeout(timer);
  }, [search, state.q, update]);

  const people = [
    { value: "__unassigned__", label: "Unassigned" },
    ...(team ?? []).map((member) => ({ value: member.id, label: member.name })),
  ];

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-60 flex-1">
          <Search aria-hidden className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-fg-subtle" />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search name, domain, industry, owner…"
            aria-label="Search accounts"
            className="pl-8"
          />
        </div>
        <Select
          aria-label="Whose accounts"
          value={state.mine ? "mine" : "all"}
          onChange={(event) => update({ mine: event.target.value === "mine" })}
          className="w-40"
        >
          <option value="all">All accounts</option>
          <option value="mine">My accounts</option>
        </Select>
        <Select
          aria-label="Sort"
          value={state.sort}
          onChange={(event) => update({ sort: event.target.value as ListAccountsSort })}
          className="w-52"
        >
          {SORTS.map((sort) => (
            <option key={sort.value} value={sort.value}>
              {sort.label}
            </option>
          ))}
        </Select>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <MultiSelect
          label="Status"
          options={[...(options?.statuses ?? []), { value: "unset", label: "No status" }]}
          value={state.status}
          onChange={(status) => update({ status })}
        />
        <MultiSelect label="ICP tier" options={options?.tiers ?? []} value={state.tier} onChange={(tier) => update({ tier })} />
        <MultiSelect label="AE" options={people} value={state.ae} onChange={(ae) => update({ ae })} />
        <MultiSelect label="SDR" options={people} value={state.sdr} onChange={(sdr) => update({ sdr })} />
        <MultiSelect
          label="Disposition"
          options={[{ value: "__empty__", label: "Unreviewed" }, ...(options?.dispositions ?? [])]}
          value={state.disposition}
          onChange={(disposition) => update({ disposition })}
        />
        <MultiSelect
          label="Lane"
          options={[{ value: "__empty__", label: "Auto / unset" }, ...(options?.lanes ?? [])]}
          value={state.lane}
          onChange={(lane) => update({ lane })}
        />
        <MultiSelect
          label="Event"
          options={[
            { value: "__empty__", label: "No event" },
            ...(options?.events ?? []).map((event) => ({ value: event, label: event })),
          ]}
          value={state.event}
          onChange={(event) => update({ event })}
        />
        {hasFilters ? (
          <Button variant="ghost" size="sm" onClick={reset}>
            <X className="h-3.5 w-3.5" /> Reset
          </Button>
        ) : null}
      </div>
    </div>
  );
}
