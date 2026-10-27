import { Search } from "lucide-react";
import { useState } from "react";

import type { CompanySearchRequest, CompanySearchRequestEmployeeRangesItem } from "@/shared/api/generated/model";
import { Button, Field, Input, MultiSelect } from "@/shared/ui";

const SIZES: { value: CompanySearchRequestEmployeeRangesItem; label: string }[] = [
  { value: "1,10", label: "1–10" },
  { value: "11,50", label: "11–50" },
  { value: "51,200", label: "51–200" },
  { value: "201,500", label: "201–500" },
  { value: "501,1000", label: "501–1,000" },
  { value: "1001,5000", label: "1,001–5,000" },
  { value: "5001,10000", label: "5,001–10,000" },
  { value: "10001,1000000", label: "10,000+" },
];

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
    .slice(0, 20);
}

export type Criteria = Omit<CompanySearchRequest, "page" | "per_page">;

/** What kind of company to look for. Every field is optional, but a search needs at least one. */
export function CompanyCriteriaForm({ onSearch, busy }: { onSearch: (criteria: Criteria) => void; busy: boolean }) {
  const [keywords, setKeywords] = useState("");
  const [locations, setLocations] = useState("");
  const [sizes, setSizes] = useState<string[]>([]);
  const [name, setName] = useState("");

  const criteria: Criteria = {
    keywords: splitList(keywords),
    locations: splitList(locations),
    employee_ranges: sizes as CompanySearchRequestEmployeeRangesItem[],
    name: name.trim() || null,
  };
  const empty = !criteria.keywords?.length && !criteria.locations?.length && !sizes.length && !criteria.name;

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!empty) onSearch(criteria);
      }}
    >
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
        <Field label="Industry or keywords" hint="Comma separated">
          <Input value={keywords} onChange={(event) => setKeywords(event.target.value)} placeholder="HR software, payroll" />
        </Field>
        <Field label="Locations" hint="Countries, states or cities">
          <Input value={locations} onChange={(event) => setLocations(event.target.value)} placeholder="United States" />
        </Field>
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium text-fg">Company size</span>
          <MultiSelect label="Employees" options={SIZES} value={sizes} onChange={setSizes} />
        </div>
        <Field label="Name contains">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Optional" />
        </Field>
      </div>
      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" loading={busy} disabled={empty}>
          <Search className="h-3.5 w-3.5" /> Search companies
        </Button>
        {empty ? <span className="text-xs text-fg-muted">Add at least one filter to search.</span> : null}
      </div>
    </form>
  );
}
