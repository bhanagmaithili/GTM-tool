// How the calculator writes numbers (spec §7): $137,500 · $130K – $145K · 4.58B tokens · 6,880 hrs.
import { BANDS, CONFIG, type Band, type PackageResult, type PricingInputs, type PricingResult } from "./pricing";

export const usd = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;
export const perHour = (n: number) => `$${n.toFixed(2)}/hr`;
export const hours = (n: number) => `${n.toLocaleString("en-US")} hrs`;
export const tokens = (billions: number) => `${billions.toFixed(2)}B tokens`;
export const percent = (share: number) => `${Math.round(share * 100)}%`;
const k = (n: number) => `${Number((n / 1000).toFixed(1))}`;

export function range(r: { low: number; high: number; capped: boolean }): string {
  return r.capped ? CONFIG.range.cap_label : `$${k(r.low)}K – $${k(r.high)}K`;
}

export function setup(s: PackageResult["setup"]): string {
  return "range" in s ? `$${k(s.range[0])}–${k(s.range[1])}K` : usd(s.amount);
}

export function mix(people: Record<Band, number>): string {
  return BANDS.filter((band) => people[band] > 0).map((band) => `${people[band]} ${band}`).join(", ");
}

export function fairUse(p: PackageResult): string {
  if (p.includedHours !== null) return hours(p.includedHours);
  if (p.tokensBillions !== null) return tokens(p.tokensBillions);
  return "No limit: client pays its own model costs";
}

const OPTION = { capacity: "Capacity", token: "Token", byom: "BYOM" } as const;
export const optionLabel = (o: PricingInputs["option"]) => OPTION[o];

/** §6.5: plain text for CRM notes. */
export function summary(inputs: PricingInputs, result: PricingResult): string {
  const t = result.team;
  const impl = inputs.implementations === null ? "implementations not given" : `${inputs.implementations} implementations/yr`;
  const lines = [
    `Team: ${t.total} (${mix(inputs.people)}) · ${impl} · ${t.className}${t.classAssumed ? " (assumed)" : ""}`,
    `Option: ${optionLabel(inputs.option)}`,
    ...result.packages.map((p) =>
      [
        `${p.name}${p.addOn ? " (add-on)" : ""}: quote ${range(p.range)}`,
        `exact ${usd(p.annualFee)}`,
        p.includedHours !== null ? hours(p.includedHours) : p.tokensBillions !== null ? tokens(p.tokensBillions) : "no limit",
        `setup ${setup(p.setup)}`,
        `pitch: ${t.pitch}`,
      ].join(" · "),
    ),
  ];
  return lines.join("\n");
}
