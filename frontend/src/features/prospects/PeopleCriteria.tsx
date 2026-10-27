import { Search } from "lucide-react";
import { useState } from "react";

import type { PeopleSearchRequestSenioritiesItem } from "@/shared/api/generated/model";
import { Button, Field, Input, MultiSelect } from "@/shared/ui";

const SENIORITIES: { value: PeopleSearchRequestSenioritiesItem; label: string }[] = [
  { value: "c_suite", label: "C-suite" },
  { value: "founder", label: "Founder" },
  { value: "owner", label: "Owner" },
  { value: "partner", label: "Partner" },
  { value: "vp", label: "VP" },
  { value: "head", label: "Head" },
  { value: "director", label: "Director" },
  { value: "manager", label: "Manager" },
  { value: "senior", label: "Senior" },
  { value: "entry", label: "Entry" },
];

export interface Criteria {
  titles: string[];
  seniorities: PeopleSearchRequestSenioritiesItem[];
  locations: string[];
  keywords: string | null;
}

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
    .slice(0, 20);
}

/** Narrow the people at an account. Empty means everyone the provider knows there. */
export function PeopleCriteria({ busy, onSearch, initial }: { busy: boolean; onSearch: (criteria: Criteria) => void; initial?: Criteria }) {
  const [titles, setTitles] = useState(initial?.titles.join(", ") ?? "");
  const [seniorities, setSeniorities] = useState<string[]>(initial?.seniorities ?? []);
  const [locations, setLocations] = useState(initial?.locations.join(", ") ?? "");
  const [keywords, setKeywords] = useState(initial?.keywords ?? "");

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        onSearch({
          titles: splitList(titles),
          seniorities: seniorities as PeopleSearchRequestSenioritiesItem[],
          locations: splitList(locations),
          keywords: keywords.trim() || null,
        });
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Job titles" hint="Comma separated; similar titles match too">
          <Input value={titles} onChange={(event) => setTitles(event.target.value)} placeholder="Implementation, Professional Services" />
        </Field>
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium text-fg">Seniority</span>
          <MultiSelect label="Any seniority" options={SENIORITIES} value={seniorities} onChange={setSeniorities} />
        </div>
        <Field label="Locations">
          <Input value={locations} onChange={(event) => setLocations(event.target.value)} placeholder="United States, London" />
        </Field>
        <Field label="Keywords">
          <Input value={keywords} onChange={(event) => setKeywords(event.target.value)} placeholder="Optional" />
        </Field>
      </div>
      <div>
        <Button type="submit" variant="primary" size="sm" loading={busy}>
          <Search /> Search people
        </Button>
      </div>
    </form>
  );
}
