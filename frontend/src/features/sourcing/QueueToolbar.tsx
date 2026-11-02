import { ListFilter } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import type { ListSourcingQueueSort, QueueFacets } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, MultiSelect, SearchInput, Select, Switch, Toolbar } from "@/shared/ui";
import { negativeLabel } from "./evidence";
import { allFiltersSet, moreFiltersSet } from "./queueFilters";

const SORTS: { value: ListSourcingQueueSort; label: string }[] = [
  { value: "default", label: "Sort: tier, then ICP fit" },
  { value: "icp_fit", label: "Sort: ICP fit" },
  { value: "intent", label: "Sort: intent" },
  { value: "revenue", label: "Sort: best revenue" },
  { value: "funding", label: "Sort: total funding" },
  { value: "last_round", label: "Sort: last round" },
  { value: "company", label: "Sort: company" },
  { value: "newest", label: "Sort: newest" },
];
const atLeast = (values: number[]) => values.map((value) => ({ value: String(value), label: `${value}+` }));
const money = (values: [number, string][]) => values.map(([value, label]) => ({ value: String(value), label }));
const REVENUE = money([[10e6, "$10M+"], [20e6, "$20M+"], [50e6, "$50M+"], [100e6, "$100M+"], [500e6, "$500M+"]]);
const FUNDING = money([[10e6, "$10M+"], [50e6, "$50M+"], [100e6, "$100M+"], [500e6, "$500M+"]]);
const WITHIN = [3, 6, 12, 24].map((value) => ({ value: String(value), label: `Within ${value} months` }));
const CYCLE = [3, 6, 9, 12].map((value) => ({ value: String(value), label: `${value}+ months` }));
const asOptions = (values: (string | number)[] | undefined) => (values ?? []).map((value) => ({ value: String(value), label: String(value) }));

function Filter({ label, name, options }: { label: string; name: string; options: { value: string; label: string }[] }) {
  const [params, setParams] = useSearchParams();
  const change = (value: string) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(name, value);
        else next.delete(name);
        return next;
      },
      { replace: true },
    );
  return (
    <Select aria-label={label} value={params.get(name) ?? ""} onChange={(event) => change(event.target.value)} className="w-auto max-w-52">
      <option value="">{label}</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </Select>
  );
}

function Flag({ label, name }: { label: string; name: string }) {
  const [params, setParams] = useSearchParams();
  const on = params.get(name) === "1";
  const change = (next: boolean) =>
    setParams(
      (current) => {
        const after = new URLSearchParams(current);
        if (next) after.set(name, "1");
        else after.delete(name);
        return after;
      },
      { replace: true },
    );
  return (
    <span className="flex items-center gap-2 text-xs text-fg-muted">
      <Switch checked={on} label={label} onChange={change} />
      {label}
    </span>
  );
}

/** Every filter in spec 18.3: the ones used on every pass first, the rest a click away. One with nothing to find in this queue isn't shown; one a link has set stays, so it can be seen and cleared. */
export function QueueToolbar({ facets, columnChooser }: { facets: QueueFacets | undefined; columnChooser: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const hidden = moreFiltersSet(params);
  const total = allFiltersSet(params);
  const [more, setMore] = useState(hidden > 0);
  const set = (key: string, value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  const setCategories = (values: string[]) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        next.delete("category");
        values.forEach((value) => next.append("category", value));
        return next;
      },
      { replace: true },
    );
  // While the choices load, everything stays, so the toolbar doesn't jump on a queue that has them.
  const listed = (name: string, count: number | undefined) => !facets || Boolean(count) || params.has(name);
  const offered = (name: string, available: string) => !facets || facets.available.includes(available) || params.has(name);
  const primary: ReactNode[] = [
    listed("verdict", facets?.verdicts.length) && <Filter key="verdict" label="Verdict" name="verdict" options={asOptions(facets?.verdicts)} />,
    listed("tier", facets?.tiers.length) && <Filter key="tier" label="Tier" name="tier" options={asOptions(facets?.tiers)} />,
    listed("fit", facets?.fit_types.length) && <Filter key="fit" label="Fit type" name="fit" options={asOptions(facets?.fit_types)} />,
    offered("icp", "icp_fit") && <Filter key="icp" label="ICP fit" name="icp" options={atLeast([9, 8, 7, 6, 5])} />,
    offered("intent", "intent") && <Filter key="intent" label="Intent" name="intent" options={atLeast([9, 8, 7, 6, 5, 3])} />,
    listed("confidence", facets?.confidences.length) && <Filter key="confidence" label="Confidence" name="confidence" options={asOptions(facets?.confidences)} />,
    listed("band", facets?.money_bands.length) && <Filter key="band" label="Money band" name="band" options={asOptions(facets?.money_bands)} />,
  ].filter(Boolean);
  const rest: ReactNode[] = [
    listed("ownership", facets?.ownerships.length) && <Filter key="ownership" label="Ownership" name="ownership" options={asOptions(facets?.ownerships)} />,
    offered("revenue", "revenue") && <Filter key="revenue" label="Best revenue" name="revenue" options={REVENUE} />,
    offered("funding", "funding") && <Filter key="funding" label="Total funding" name="funding" options={FUNDING} />,
    offered("round_within", "last_round") && <Filter key="round_within" label="Last round" name="round_within" options={WITHIN} />,
    listed("region", facets?.regions.length) && <Filter key="region" label="Region" name="region" options={asOptions(facets?.regions)} />,
    listed("category", facets?.categories.length) && <MultiSelect key="category" label="Category" options={asOptions(facets?.categories)} value={params.getAll("category")} onChange={setCategories} />,
    listed("negative", facets?.negative_types.length) && <Filter key="negative" label="Negative signals" name="negative" options={[{ value: "any", label: "Any" }, ...(facets?.negative_types ?? []).map((type) => ({ value: type, label: negativeLabel(type) }))]} />,
    offered("cycle", "cycle") && <Filter key="cycle" label="Implementation cycle" name="cycle" options={CYCLE} />,
    listed("source", facets?.sources.length) && <Filter key="source" label="Source" name="source" options={facets?.sources ?? []} />,
    listed("round", facets?.rounds.length) && <Filter key="round" label="Round" name="round" options={asOptions(facets?.rounds)} />,
    offered("ps_hiring", "ps_hiring") && <Flag key="ps_hiring" label="PS hiring" name="ps_hiring" />,
    offered("past", "past_context") && <Flag key="past" label="Has past context" name="past" />,
  ].filter(Boolean);
  return (
    <Toolbar>
      <SearchInput value={params.get("q") ?? ""} onChange={(value) => set("q", value)} placeholder="Company or domain" aria-label="Search this queue" className="w-full sm:w-56" />
      <div className={cn("contents", !more && "max-md:hidden")}>{primary}</div>
      <Select aria-label="Sort" value={params.get("sort") ?? "default"} onChange={(event) => set("sort", event.target.value === "default" ? null : event.target.value)} className="w-auto max-w-52">
        {SORTS.map((sort) => (
          <option key={sort.value} value={sort.value}>
            {sort.label}
          </option>
        ))}
      </Select>
      {more ? rest : null}
      {/* On a phone this button also holds the first row of filters. */}
      <Button variant="ghost" size="sm" aria-expanded={more} className={cn(!rest.length && "md:hidden", !rest.length && !primary.length && "hidden")} onClick={() => setMore(!more)}>
        <ListFilter />
        <span className="md:hidden">{more ? "Fewer filters" : total ? `Filters · ${total}` : "Filters"}</span>
        <span className="max-md:hidden">{more ? "Fewer filters" : hidden ? `More filters · ${hidden}` : "More filters"}</span>
      </Button>
      <div className="flex items-center gap-2 sm:ml-auto">
        {columnChooser}
        {offered("test", "test") ? <Flag label="Show test runs" name="test" /> : null}
      </div>
    </Toolbar>
  );
}
