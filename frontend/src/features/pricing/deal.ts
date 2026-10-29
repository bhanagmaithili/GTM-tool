/**
 * Views built on the pricing rules for the screen: how far the pool can stretch before approval, the three options side by
 * side, and what the whole deal adds up to in year one. Nothing here prices anything itself; every fee comes from `price`.
 */
import { CONFIG, price, type PackageKey, type PackageResult, type PricingConfig, type PricingInputs, type PricingOption } from "./pricing";

export const OPTIONS: PricingOption[] = ["capacity", "token", "byom"];

/** The most hours that keep each floor status (§5.7), rounded down to the hours step so the limit itself still qualifies. */
export function hourLimits(standardHours: number, config: PricingConfig = CONFIG) {
  const step = config.rounding.hours;
  const down = (n: number) => Math.floor(n / step) * step;
  return { noApproval: down(standardHours / config.floor.list_ratio), withApproval: down(standardHours / config.floor.approval_ratio) };
}

export interface OptionRow {
  key: PackageKey;
  name: string;
  fees: Record<PricingOption, number>;
  hours: number;
  tokensBillions: number;
}

/** Every selected package under all three options, from the same inputs. */
export function compareOptions(inputs: PricingInputs, config: PricingConfig = CONFIG): OptionRow[] {
  const by = Object.fromEntries(OPTIONS.map((option) => [option, price({ ...inputs, option, hoursOverride: {} }, config)?.packages ?? []])) as Record<PricingOption, PackageResult[]>;
  return by.capacity.map((p, i) => ({
    key: p.key,
    name: p.name,
    fees: { capacity: p.annualFee, token: by.token[i].annualFee, byom: by.byom[i].annualFee },
    hours: p.includedHours ?? p.standardHours,
    tokensBillions: by.token[i].tokensBillions ?? 0,
  }));
}

export interface DealTotal {
  /** The packages that make up the deal: a selected P1 bundle already includes the P2 and P3 modules. */
  counted: PackageKey[];
  /** Modules picked alongside P1 that the bundle already covers. */
  coveredByBundle: PackageKey[];
  annual: number;
  setupLow: number;
  setupHigh: number;
}

/** Year one for the option on screen: the annual fees plus the one-time setup (a range where any setup is a range). */
export function dealTotal(packages: PackageResult[], config: PricingConfig = CONFIG): DealTotal {
  const hasBundle = packages.some((p) => p.key === "P1");
  const covered = (p: PackageResult) => hasBundle && p.key !== "P1" && config.packages[p.key].in_bundle;
  const counted = packages.filter((p) => !covered(p));
  let setupLow = 0;
  let setupHigh = 0;
  for (const p of counted) {
    if ("range" in p.setup) {
      setupLow += p.setup.range[0];
      setupHigh += p.setup.range[1];
    } else {
      setupLow += p.setup.amount;
      setupHigh += p.setup.amount;
    }
  }
  return {
    counted: counted.map((p) => p.key),
    coveredByBundle: packages.filter(covered).map((p) => p.key),
    annual: counted.reduce((sum, p) => sum + p.annualFee, 0),
    setupLow,
    setupHigh,
  };
}

/** Where the ratio falls on the class scale, for the gauge: each class's index, the current one, and its bounds. */
export function classScale(ratio: number | null, config: PricingConfig = CONFIG) {
  const classes = config.classes.map((c, i) => ({ name: c.name, from: i === 0 ? 0 : (config.classes[i - 1].max_ratio ?? 0), to: c.max_ratio }));
  const current = ratio === null ? config.classes.findIndex((c) => c.name === config.default_class) : classes.findIndex((c) => c.to === null || ratio <= c.to);
  return { classes, current };
}
