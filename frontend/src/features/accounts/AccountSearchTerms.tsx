import { useGetAccountSearchTerms } from "@/shared/api/generated/accounts/accounts";
import { TermChips } from "@/features/prospects/SearchTerms";
import { termsOf } from "@/features/prospects/searchTerms";

/** A pasted list of account names on the Accounts list: matched exactly unless the broad search is asked for, with what each name found. */
export function AccountSearchTerms({
  value,
  onChange,
  broad,
  onBroad,
}: {
  value: string;
  onChange: (next: string) => void;
  broad: boolean;
  onBroad: (next: boolean) => void;
}) {
  const listed = termsOf(value).length >= 2;
  const found = useGetAccountSearchTerms(
    { q: value },
    { query: { enabled: listed && !broad, staleTime: 30_000 } },
  ).data;
  return (
    <TermChips
      value={value}
      onChange={onChange}
      broad={broad}
      onBroad={onBroad}
      broadNote="Matching words anywhere in the name, domain and owners."
      found={found}
    />
  );
}
