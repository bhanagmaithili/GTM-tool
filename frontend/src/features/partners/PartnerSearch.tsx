import { usePartnerSearchTerms } from "@/shared/api/generated/partner-accounts/partner-accounts";
import { TermChips } from "@/features/prospects/SearchTerms";
import { termsOf } from "@/features/prospects/searchTerms";
import { SearchInput } from "@/shared/ui";

/** The partner Accounts search box: a list pasted one per line becomes one name each, and chips show what each name found (a name no partner account has is flagged). */
export function PartnerSearch({ value, onChange, broad, onBroad }: { value: string; onChange: (next: string) => void; broad: boolean; onBroad: (next: boolean) => void }) {
  const listed = termsOf(value).length >= 2;
  const found = usePartnerSearchTerms({ q: value }, { query: { enabled: listed && !broad, staleTime: 30_000 } }).data;
  return (
    <div className="flex w-full flex-col gap-1 sm:w-64">
      <SearchInput
        value={value}
        onChange={onChange}
        placeholder="Find a partner, or several: Coupa, Docebo…"
        aria-label="Find a partner"
        onPaste={(event) => {
          const pasted = event.clipboardData.getData("text");
          if (!/[\r\n]/.test(pasted)) return;
          event.preventDefault();
          onChange([value, ...termsOf(pasted)].filter(Boolean).join(", "));
        }}
      />
      <TermChips value={value} onChange={onChange} broad={broad} onBroad={onBroad} broadNote="Matching words anywhere in the name and domain." found={found} />
    </div>
  );
}
