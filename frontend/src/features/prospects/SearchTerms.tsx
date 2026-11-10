import { AlertTriangle, X } from "lucide-react";

import { useGetSearchTerms } from "@/shared/api/generated/prospects/prospects";
import { formatNumber } from "@/shared/lib/format";
import { termsOf, withoutTerm } from "./searchTerms";

export interface TermCount {
  term: string;
  accounts: number;
  /** Absent on a list of accounts, where the accounts are the count. */
  people?: number;
}
interface Props {
  value: string;
  onChange: (next: string) => void;
  broad: boolean;
  onBroad: (next: boolean) => void;
  /** What the broad search looks in, in words. */
  broadNote?: string;
}

/** What a chip says it found: the people (and how many accounts, when more than one), or just the accounts on the Accounts list. */
function countWords(row: TermCount): string {
  if (row.accounts === 0 && !row.people) return "not found";
  if (row.people === undefined)
    return row.accounts > 1 ? `${row.accounts} accounts` : "";
  return row.accounts > 1
    ? `${formatNumber(row.people)} · ${row.accounts} accounts`
    : formatNumber(row.people);
}

/**
 * Each account in a many-account search as a chip you can take out, so the box doesn't hide what's being searched. One term needs none.
 * A list is matched exactly (account name or domain, a person's full name, an email; case and spaces ignored) unless "Match names exactly" is off,
 * and each chip says what it found: a name no account has is flagged, with one line adding it up (Rakesh, 10 Nov).
 */
export function SearchTerms(props: Props) {
  const listed = termsOf(props.value).length >= 2;
  const found = useGetSearchTerms(
    { q: props.value },
    { query: { enabled: listed && !props.broad, staleTime: 30_000 } },
  ).data;
  return <TermChips {...props} found={found} />;
}

/** The chips and the toggle, given what each name found. Shared with the Accounts list. */
export function TermChips({
  value,
  onChange,
  broad,
  onBroad,
  broadNote = "Matching words anywhere: titles, emails and company names.",
  found,
}: Props & { found: TermCount[] | undefined }) {
  const terms = termsOf(value);
  if (terms.length < 2) return null;
  const byTerm = new Map((found ?? []).map((row) => [row.term, row]));
  const missing = (found ?? []).filter(
    (row) => countWords(row) === "not found",
  );
  return (
    <div className="flex flex-col gap-1">
      <ul className="flex flex-wrap gap-1" aria-label="Searching for">
        {terms.map((term) => {
          const row = byTerm.get(term);
          const words = !broad && row ? countWords(row) : "";
          return (
            <li
              key={term}
              className={`inline-flex max-w-full items-center gap-1 rounded-full border py-0.5 pr-1 pl-2 text-xs text-fg ${words === "not found" ? "border-warning bg-warning-soft" : "border-line bg-surface-overlay"}`}
            >
              <span className="truncate">{term}</span>
              {words ? (
                <span className="text-fg-subtle tabular-nums">{words}</span>
              ) : null}
              <button
                type="button"
                aria-label={`Stop searching for ${term}`}
                onClick={() => onChange(withoutTerm(value, term))}
                className="grid size-4 place-items-center rounded-full text-fg-subtle hover:bg-surface hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              >
                <X aria-hidden className="size-3" />
              </button>
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
        <label className="inline-flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={!broad}
            onChange={(event) => onBroad(!event.target.checked)}
          />
          Match names exactly
        </label>
        {broad ? (
          <span>{broadNote}</span>
        ) : found ? (
          <span className="inline-flex items-center gap-1">
            {missing.length ? (
              <AlertTriangle aria-hidden className="size-3 text-warning" />
            ) : null}
            {terms.length} names, {terms.length - missing.length} found
            {missing.length
              ? `. Not found: ${missing.map((row) => row.term).join(", ")}`
              : ""}
          </span>
        ) : null}
      </div>
    </div>
  );
}
