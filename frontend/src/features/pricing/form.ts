// The calculator's form: what the AE types, kept as text so a field can be blank or half typed.
import type { Band, PackageKey, PricingOption } from "./pricing";

export type Preset = "onshore" | "30_offshore" | "30_nearshore" | "custom";
export const PRESETS: Record<Exclude<Preset, "custom">, Record<Band, number>> = {
  onshore: { onshore: 100, nearshore: 0, offshore: 0 },
  "30_offshore": { onshore: 30, nearshore: 0, offshore: 70 },
  "30_nearshore": { onshore: 30, nearshore: 70, offshore: 0 },
};

export interface Form {
  people: Record<Band, string>;
  cost: Record<Band, string>;
  implementations: string;
  option: PricingOption;
  packages: PackageKey[];
  overrides: Partial<Record<PackageKey, string>>;
  quick: { on: boolean; total: string; preset: Preset; custom: Record<Band, string> };
}

export const EMPTY: Form = {
  people: { onshore: "", nearshore: "", offshore: "" },
  cost: { onshore: "", nearshore: "", offshore: "" },
  implementations: "",
  option: "capacity",
  packages: ["P1"],
  overrides: {},
  quick: { on: false, total: "", preset: "30_offshore", custom: { onshore: "", nearshore: "", offshore: "" } },
};

/** A whole number from a field, or null when it's blank or not a number. */
export const whole = (value: string) => (value.trim() === "" || !Number.isFinite(Number(value)) ? null : Math.max(0, Math.floor(Number(value))));
