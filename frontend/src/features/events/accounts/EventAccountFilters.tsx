import { MultiSelect } from "@/shared/ui";

import { humanise } from "../logistics/shared";
import { NO_STATUS, peopleOptions, type OwnerFilter, type Row } from "./ownerFilter";
import type { Person } from "./OwnerPicker";

/** The AE, SDR (each with Unassigned) and Status filters of the Accounts list, over this event's list. */
export function EventOwnerFilters({ value, onChange, team, rows }: { value: OwnerFilter; onChange: (next: OwnerFilter) => void; team: Person[]; rows: Row[] }) {
  const people = peopleOptions(team, rows);
  const seen = [...new Set(rows.map((row) => row.status).filter((status): status is string => Boolean(status)))].sort();
  const statuses = [...seen.map((status) => ({ value: status, label: humanise(status) })), { value: NO_STATUS, label: "No status" }];
  return (
    <>
      <MultiSelect label="AE" options={people} value={value.ae} onChange={(ae) => onChange({ ...value, ae })} />
      <MultiSelect label="SDR" options={people} value={value.sdr} onChange={(sdr) => onChange({ ...value, sdr })} />
      <MultiSelect label="Status" options={statuses} value={value.status} onChange={(status) => onChange({ ...value, status })} />
    </>
  );
}
