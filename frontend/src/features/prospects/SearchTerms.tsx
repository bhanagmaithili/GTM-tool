import { X } from "lucide-react";

import { termsOf, withoutTerm } from "./searchTerms";

/** Each account in a many-account search as a chip you can take out, so the box doesn't hide what's being searched. One term needs none. */
export function SearchTerms({ value, onChange }: { value: string; onChange: (next: string) => void }) {
  const terms = termsOf(value);
  if (terms.length < 2) return null;
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Searching for">
      {terms.map((term) => (
        <li key={term} className="inline-flex max-w-full items-center gap-1 rounded-full border border-line bg-surface-overlay py-0.5 pr-1 pl-2 text-xs text-fg">
          <span className="truncate">{term}</span>
          <button type="button" aria-label={`Stop searching for ${term}`} onClick={() => onChange(withoutTerm(value, term))} className="grid size-4 place-items-center rounded-full text-fg-subtle hover:bg-surface hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <X aria-hidden className="size-3" />
          </button>
        </li>
      ))}
    </ul>
  );
}
