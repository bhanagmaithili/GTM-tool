import type { Person } from "./OwnerPicker";

export const NO_STATUS = "__empty__";

/** The same choice the Accounts list's AE and SDR filters have for "nobody". */
export const UNASSIGNED = "__unassigned__";

/** Who owns a company on this event's list (its AE and SDR), and its CRM status: what Annie narrows the table by to assign and to clear. */
export interface OwnerFilter { ae: string[]; sdr: string[]; status: string[] }
export const NO_OWNER_FILTER: OwnerFilter = { ae: [], sdr: [], status: [] };

export interface Row { ae?: Person | null; sdr?: Person | null; status?: string | null }

const inSlot = (person: Person | null | undefined, asked: string[]) => !asked.length || (person ? asked.includes(person.id) : asked.includes(UNASSIGNED));

/** The company's AE (or none) is one asked for, its SDR likewise, and its status; a filter with nothing picked lets everything through. */
export const ownersFit = (row: Row, filter: OwnerFilter) =>
  inSlot(row.ae, filter.ae) && inSlot(row.sdr, filter.sdr) && (!filter.status.length || filter.status.includes(row.status ?? NO_STATUS));

/** Everyone on the team, plus any owner on the list who is not (they left), so a filter can still find their companies. */
export function peopleOptions(team: Person[], rows: Row[]) {
  const known = new Map(team.map((person) => [person.id, person.name]));
  for (const row of rows) for (const owner of [row.ae, row.sdr]) if (owner && !known.has(owner.id)) known.set(owner.id, `${owner.name} (left)`);
  return [{ value: UNASSIGNED, label: "Unassigned" }, ...[...known].map(([value, label]) => ({ value, label }))];
}

