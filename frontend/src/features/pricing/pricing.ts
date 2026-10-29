/**
 * The deal pricing calculator's rules (Deal Pricing Calculator build spec v1.0, §5). A pure module: results depend only on
 * the inputs and the config, with no UI code, so it can be tested and reused by the quote tool later. Every number comes from
 * pricing-config.json; none is written here.
 */
import defaults from "./pricing-config.json";

export type Band = "onshore" | "nearshore" | "offshore";
export type PackageKey = "P1" | "P2_OLLIE" | "P3_CONFIG" | "P3_TESTING" | "P3_MIGRATION" | "P4_PRESALES";
export type PricingOption = "capacity" | "token" | "byom";
export type Pitch = "Capacity" | "Hours";
export type FloorStatus = "ok" | "approval" | "not_allowed";

export type PricingConfig = typeof defaults;
export const CONFIG: PricingConfig = defaults;
export const BANDS: Band[] = ["onshore", "nearshore", "offshore"];
export const PACKAGES: PackageKey[] = ["P1", "P2_OLLIE", "P3_CONFIG", "P3_TESTING", "P3_MIGRATION", "P4_PRESALES"];
const MODULES: PackageKey[] = ["P2_OLLIE", "P3_CONFIG", "P3_TESTING", "P3_MIGRATION"];

export interface PricingInputs {
  people: Record<Band, number>;
  /** Blank (null) uses the band default; only the pitch check reads it. */
  loadedCost: Record<Band, number | null>;
  implementations: number | null;
  option: PricingOption;
  packages: PackageKey[];
  /** Capacity option only: hours to include instead of the standard pool. */
  hoursOverride: Partial<Record<PackageKey, number | null>>;
}

export interface Floor {
  status: FloorStatus | "ignored";
  defaultPricePerHour: number;
  newPricePerHour: number;
}

export interface PackageResult {
  key: PackageKey;
  name: string;
  addOn: boolean;
  /** The managed (Capacity and Token) annual fee, after the uplift and any minimum. */
  managedFee: number;
  /** The fee for the option on screen. */
  annualFee: number;
  atMinimum: boolean;
  range: { low: number; high: number; capped: boolean };
  standardHours: number;
  /** Capacity: the hours the client gets (the override when it applies). */
  includedHours: number | null;
  tokensBillions: number | null;
  pricePerHour: number | null;
  overagePerHour: number | null;
  topUpBlock: number | null;
  shareOfCapacity: number | null;
  extraPeople: number | null;
  setup: { range: [number, number] } | { amount: number };
  floor: Floor | null;
  /** When the pitch is Capacity: the other two options' fees, shown beside the Capacity fee. */
  alternatives: { token: number; byom: number } | null;
}

export interface TeamResult {
  total: number;
  ratio: number | null;
  className: string;
  classAssumed: boolean;
  uplift: number;
  pitch: Pitch;
  dominant: Band;
  clientCostPerHour: number;
  ourRate: number;
}

export interface Bundle {
  p1Range: { low: number; high: number; capped: boolean };
  /** Present when all four P2/P3 modules are selected. */
  separately: { total: number; percentMore: number } | null;
  addOns: PackageKey[];
}

export interface PricingResult {
  team: TeamResult;
  packages: PackageResult[];
  bundle: Bundle | null;
}

/** Half up, to the nearest step. Money is taken to the cent first so float noise (0.1 + 0.2) can't tip a half. */
export function roundTo(value: number, step: number): number {
  return Math.floor(cents(value) / step + 0.5) * step;
}
const cents = (value: number) => Math.round(value * 100) / 100;
const floorTo = (value: number, step: number) => Math.floor(cents(value) / step) * step;
const ceilTo = (value: number, step: number) => Math.ceil(cents(value) / step) * step;

export function totalPeople(people: Record<Band, number>): number {
  return BANDS.reduce((sum, band) => sum + Math.max(0, people[band] || 0), 0);
}

/** The complexity class for a ratio of implementations a year to people; blank implementations assume the default class. */
export function classOf(ratio: number | null, config: PricingConfig = CONFIG) {
  if (ratio === null) return config.classes.find((c) => c.name === config.default_class) ?? config.classes[0];
  return config.classes.find((c) => c.max_ratio === null || ratio <= c.max_ratio) ?? config.classes[config.classes.length - 1];
}

/** The band a loaded cost looks like, by each band's minimum. */
export function bandForCost(cost: number, config: PricingConfig = CONFIG): Band {
  return [...BANDS].sort((a, b) => config.bands[b].loaded_cost_min - config.bands[a].loaded_cost_min).find((band) => cost >= config.bands[band].loaded_cost_min) ?? "offshore";
}

export function rangeFor(fee: number, isP1: boolean, config: PricingConfig = CONFIG) {
  let low = floorTo(fee * (1 - config.range.spread), config.range.step);
  const high = ceilTo(fee * (1 + config.range.spread), config.range.step);
  if (isP1 && config.min_annual_fee.P1 !== null) low = Math.max(low, config.min_annual_fee.P1);
  return { low, high, capped: high > config.range.cap_display_above };
}

export function team(inputs: PricingInputs, config: PricingConfig = CONFIG): TeamResult {
  const total = totalPeople(inputs.people);
  const ratio = inputs.implementations === null || total === 0 ? null : inputs.implementations / total;
  const cls = classOf(ratio, config);
  // The band with the most people; a tie goes to the cheaper band.
  const dominant = [...BANDS]
    .filter((band) => inputs.people[band] > 0)
    .sort((a, b) => inputs.people[b] - inputs.people[a] || config.bands[a].price_per_person - config.bands[b].price_per_person)[0] ?? "onshore";
  const cost = inputs.loadedCost[dominant] ?? config.bands[dominant].default_loaded_cost;
  const clientCostPerHour = cost / config.productive_hours_per_person;
  const ourRate = config.bands[dominant].hourly_rate;
  return {
    total, ratio, className: cls.name, classAssumed: ratio === null, uplift: cls.uplift, dominant, clientCostPerHour, ourRate,
    pitch: clientCostPerHour < ourRate * config.pitch.capacity_margin ? "Capacity" : "Hours",
  };
}

interface Managed {
  fee: number;
  hours: number;
  atMinimum: boolean;
}

/** §5.2: the managed annual fee and the standard included hours for one package. */
export function managed(key: PackageKey, people: Record<Band, number>, uplift: number, config: PricingConfig = CONFIG): Managed {
  const share = config.packages[key].share;
  let base = 0;
  let rawHours = 0;
  for (const band of BANDS) {
    const bandFee = Math.max(0, people[band] || 0) * config.bands[band].price_per_person * share;
    base += bandFee;
    rawHours += bandFee / config.bands[band].hourly_rate;
  }
  const minimum = key === "P1" ? config.min_annual_fee.P1 : config.min_annual_fee.module;
  let scale = 1;
  if (minimum !== null && base > 0 && base < minimum) {
    scale = minimum / base; // hours scale up with the minimum
    base = minimum;
  }
  return { fee: roundTo(base * uplift, config.rounding.fee), hours: roundTo(rawHours * scale, config.rounding.hours), atMinimum: scale > 1 };
}

const byomFee = (fee: number, config: PricingConfig) => roundTo(fee * (1 - config.byom.discount), config.rounding.fee);
const tokens = (fee: number, config: PricingConfig) => (fee * config.token.share_of_contract) / config.token.price_per_million / 1000;

export function floorStatus(fee: number, standardHours: number, override: number, config: PricingConfig = CONFIG): Floor {
  const defaultPricePerHour = fee / standardHours;
  const newPricePerHour = fee / override;
  if (override <= standardHours) return { status: "ignored", defaultPricePerHour, newPricePerHour: defaultPricePerHour };
  const status: FloorStatus =
    newPricePerHour >= defaultPricePerHour * config.floor.list_ratio ? "ok" : newPricePerHour >= defaultPricePerHour * config.floor.approval_ratio ? "approval" : "not_allowed";
  return { status, defaultPricePerHour, newPricePerHour };
}

function packageResult(key: PackageKey, inputs: PricingInputs, t: TeamResult, config: PricingConfig): PackageResult {
  const pkg = config.packages[key];
  const m = managed(key, inputs.people, t.uplift, config);
  const annualFee = inputs.option === "byom" ? byomFee(m.fee, config) : m.fee;
  const capacity = inputs.option === "capacity";
  const override = inputs.hoursOverride[key];
  const floor = capacity && override ? floorStatus(annualFee, m.hours, override, config) : null;
  const hours = floor && floor.status !== "ignored" && override ? override : m.hours;
  const pricePerHour = capacity && hours > 0 ? annualFee / hours : null;
  const cls = classOf(t.ratio, config);
  const classSetup = (cls.setup as Record<string, number[] | undefined>)[key];
  return {
    key, name: pkg.name, addOn: !pkg.in_bundle, managedFee: m.fee, annualFee, atMinimum: m.atMinimum,
    range: rangeFor(annualFee, key === "P1", config), standardHours: m.hours,
    includedHours: capacity ? hours : null,
    tokensBillions: inputs.option === "token" ? tokens(annualFee, config) : null,
    pricePerHour, overagePerHour: pricePerHour === null ? null : pricePerHour * config.overage.multiplier,
    topUpBlock: pricePerHour === null ? null : config.topup.block_hours * pricePerHour,
    shareOfCapacity: capacity && t.total > 0 ? hours / (t.total * config.productive_hours_per_person) : null,
    extraPeople: capacity ? Math.round((hours / config.productive_hours_per_person) * 10) / 10 : null,
    // The setup fee is the same for every option: BYOM never reduces it.
    setup: pkg.setup === "class" && classSetup ? { range: [classSetup[0], classSetup[1]] } : { amount: roundTo(m.fee * config.setup_percent_of_module_fee, config.rounding.fee) },
    floor,
    alternatives: capacity && t.pitch === "Capacity" ? { token: m.fee, byom: byomFee(m.fee, config) } : null,
  };
}

/** Everything the results panel shows; null until the team has at least one person. */
export function price(inputs: PricingInputs, config: PricingConfig = CONFIG): PricingResult | null {
  const t = team(inputs, config);
  if (t.total < 1) return null;
  const packages = PACKAGES.filter((key) => inputs.packages.includes(key)).map((key) => packageResult(key, inputs, t, config));
  const modules = inputs.packages.filter((key) => MODULES.includes(key));
  let bundle: Bundle | null = null;
  if (modules.length) {
    const p1Fee = managed("P1", inputs.people, t.uplift, config).fee;
    const all = MODULES.every((key) => inputs.packages.includes(key));
    const separate = MODULES.reduce((sum, key) => sum + managed(key, inputs.people, t.uplift, config).fee, 0);
    bundle = {
      p1Range: rangeFor(p1Fee, true, config),
      separately: all ? { total: separate, percentMore: Math.round((separate / p1Fee - 1) * 100) } : null,
      addOns: inputs.packages.filter((key) => !config.packages[key].in_bundle),
    };
  }
  return { team: t, packages, bundle };
}

/** §3 quick entry: fill the bands from a total and a split. Onshore rounds down; the remainder goes to the other band. */
export function split(total: number, shares: Record<Band, number>): Record<Band, number> {
  const onshore = Math.floor((total * shares.onshore) / 100);
  if (shares.nearshore && shares.offshore) {
    const nearshore = Math.floor((total * shares.nearshore) / 100);
    return { onshore, nearshore, offshore: total - onshore - nearshore };
  }
  return shares.nearshore ? { onshore, nearshore: total - onshore, offshore: 0 } : { onshore, nearshore: 0, offshore: total - onshore };
}
