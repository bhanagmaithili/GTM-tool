import type { DealDetail } from "@/shared/api/generated/model";
import { money } from "@/shared/lib/money";
import { Field, Input } from "@/shared/ui";
import type { AcvCheck, AcvDraft } from "./stageAcv";

interface Props {
  deal: DealDetail;
  draft: AcvDraft;
  check: AcvCheck;
  onChange: (draft: AcvDraft) => void;
}

/** The first-year ACV a stage asks for as a deal moves there (and the deal's value, when it has none yet). */
export function StageAcvFields({ deal, draft, check, onChange }: Props) {
  if (check.blocked) return <p className="rounded-lg border border-warning/40 bg-warning-soft p-3 text-sm text-fg">{check.blocked}</p>;
  if (!check.editable) {
    return (
      <p className="text-sm text-fg-muted">
        First-year ACV: <span className="font-medium text-fg">{money(deal.first_year_acv ?? 0, deal.currency)}</span>, as recorded on the deal.
      </p>
    );
  }
  const who = deal.owner ? `${deal.owner.name}'s` : "the AE's";
  return (
    <div className="flex flex-col gap-3">
      {check.needsValue ? (
        <Field label={`Deal value (${deal.currency})`} hint="The deal has no value yet.">
          <Input type="number" min={0} inputMode="decimal" value={draft.value} onChange={(event) => onChange({ ...draft, value: event.target.value })} />
        </Field>
      ) : null}
      <Field
        label={`First-year ACV (${deal.currency})`}
        error={check.error ?? undefined}
        hint={`What it counts toward ${who} quota on the sales plan: for a multi-year contract, the first year only.${deal.value !== null ? ` The deal's value is ${money(deal.value, deal.currency)}.` : ""}`}
      >
        <Input type="number" min={0} inputMode="decimal" value={draft.acv} onChange={(event) => onChange({ ...draft, acv: event.target.value })} />
      </Field>
    </div>
  );
}
