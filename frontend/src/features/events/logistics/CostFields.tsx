import { Input, Select } from "@/shared/ui";
import { CURRENCIES, type Cost } from "./shared";

/** An amount in its own currency, and whether VAT is in it. */
export function CostFields({ value, onChange, label }: { value: Cost; onChange: (next: Cost) => void; label: string }) {
  return (
    <span className="flex flex-wrap items-center gap-1">
      <Input aria-label={`${label} amount`} inputMode="decimal" className="w-24" value={value.amount} onChange={(e) => onChange({ ...value, amount: e.target.value })} />
      <Select aria-label={`${label} currency`} className="w-auto min-w-20" value={value.currency} onChange={(e) => onChange({ ...value, currency: e.target.value })}>
        {CURRENCIES.map((c) => <option key={c}>{c}</option>)}
      </Select>
      <Select aria-label={`${label} VAT`} className="w-auto min-w-36" value={value.vat} onChange={(e) => onChange({ ...value, vat: e.target.value as Cost["vat"] })}>
        <option value="">VAT unknown</option>
        <option value="yes">VAT included</option>
        <option value="no">No VAT</option>
      </Select>
    </span>
  );
}

