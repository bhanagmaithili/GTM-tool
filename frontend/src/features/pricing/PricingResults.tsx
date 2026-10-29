import { DealPanel } from "./DealPanel";
import { PackageCard } from "./PackageCard";
import type { Band, PackageKey, PricingInputs, PricingOption, PricingResult } from "./pricing";
import { TeamPanel } from "./TeamPanel";

interface Props {
  result: PricingResult;
  inputs: PricingInputs;
  people: Record<Band, number>;
  safe: boolean;
  overrides: Partial<Record<PackageKey, string>>;
  onOverride: (key: PackageKey, value: string) => void;
  onOption: (option: PricingOption) => void;
}

/** §6.2: the team, a card per package (the first one, usually the P1 bundle, larger), then the bundle and the deal. */
export function PricingResults({ result, inputs, people, safe, overrides, onOverride, onOption }: Props) {
  const [first, ...rest] = result.packages;
  const card = (p: (typeof result.packages)[number], lead: boolean) => (
    <PackageCard key={p.key} p={p} pitch={result.team.pitch} safe={safe} lead={lead} override={overrides[p.key] ?? ""} onOverride={onOverride} />
  );
  return (
    <div className="flex flex-col gap-4">
      <TeamPanel team={result.team} people={people} safe={safe} />
      {first ? (
        <>
          {card(first, true)}
          {rest.length ? <div className="grid gap-4 2xl:grid-cols-2">{rest.map((p) => card(p, false))}</div> : null}
        </>
      ) : (
        <p className="rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-fg-muted">Pick at least one package.</p>
      )}
      <DealPanel result={result} inputs={inputs} safe={safe} onOption={onOption} />
    </div>
  );
}
