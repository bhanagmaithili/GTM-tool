import { ChevronRight, Minus, Plus } from "lucide-react";

import { cn } from "@/shared/lib/cn";
import { Button, Input, Segmented, Select, Switch, Tag } from "@/shared/ui";
import { BAND_DOT } from "./bands";
import { BANDS, CONFIG, PACKAGES, bandForCost } from "./pricing";
import { usd } from "./format";
import { whole, type Form, type Preset } from "./form";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2.5">
      <h2 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">{title}</h2>
      {children}
    </section>
  );
}

interface FieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  hint?: React.ReactNode;
  placeholder?: string;
  dot?: string;
  autoFocus?: boolean;
  /** Show − and + buttons that step by one. */
  stepper?: boolean;
}

function NumberField({ id, label, value, onChange, hint, placeholder = "0", dot, autoFocus, stepper }: FieldProps) {
  const step = (by: number) => onChange(String(Math.max(0, (whole(value) ?? 0) + by)));
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5">
      <label htmlFor={id} className="flex items-center gap-2 text-sm text-fg">
        {dot ? <span aria-hidden className={cn("size-2 shrink-0 rounded-full", dot)} /> : null}
        {label}
      </label>
      <div className="flex items-center gap-1">
        {stepper ? (
          <Button size="icon-sm" variant="ghost" aria-label={`One less: ${label}`} onClick={() => step(-1)} disabled={!whole(value)}>
            <Minus />
          </Button>
        ) : null}
        <Input id={id} type="number" inputMode="numeric" min={0} placeholder={placeholder} value={value} autoFocus={autoFocus}
               onChange={(e) => onChange(e.target.value)} className="h-9 w-24 text-right text-base tabular-nums" />  {/* prettier-ignore */}
        {stepper ? (
          <Button size="icon-sm" variant="ghost" aria-label={`One more: ${label}`} onClick={() => step(1)}>
            <Plus />
          </Button>
        ) : null}
      </div>
      {hint ? <div className="col-span-2 text-xs text-fg-muted">{hint}</div> : null}
    </div>
  );
}

const OPTIONS = [
  { value: "capacity", label: "Capacity" },
  { value: "token", label: "Token" },
  { value: "byom", label: "BYOM" },
] as const;

interface Props {
  form: Form;
  safe: boolean;
  set: (patch: Partial<Form>) => void;
  setQuick: (patch: Partial<Form["quick"]>) => void;
}

/** §6.1: team, implementations, pricing option and packages, in that order. */
export function PricingInputs({ form, safe, set, setQuick }: Props) {
  const q = form.quick;
  return (
    <div className="flex flex-col gap-6">
      <Section title="Team">
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm text-fg">Quick entry: total and split</span>
          <Switch checked={q.on} onChange={(on) => setQuick({ on })} label="Quick entry" />
        </div>
        {q.on ? (
          <div className="flex flex-col gap-2.5 rounded-lg bg-surface-raised p-3">
            <NumberField id="quick-total" label="Total people" value={q.total} onChange={(total) => setQuick({ total })} />
            <Select aria-label="Split" value={q.preset} onChange={(e) => setQuick({ preset: e.target.value as Preset })}>
              <option value="onshore">100% onshore</option>
              <option value="30_offshore">30% onshore / 70% offshore</option>
              <option value="30_nearshore">30% onshore / 70% nearshore</option>
              <option value="custom">Custom %</option>
            </Select>
            {q.preset === "custom"
              ? BANDS.map((band) => (
                  <NumberField key={band} id={`quick-${band}`} label={`${CONFIG.bands[band].label} %`} value={q.custom[band]}
                               onChange={(v) => setQuick({ custom: { ...q.custom, [band]: v } })} />  // prettier-ignore
                ))
              : null}
          </div>
        ) : null}
        {BANDS.map((band) => (
          <NumberField
            key={band}
            stepper
            dot={BAND_DOT[band]}
            autoFocus={band === "onshore"}
            id={`people-${band}`}
            label={`${CONFIG.bands[band].label} headcount`}
            value={form.people[band]}
            onChange={(v) => set({ people: { ...form.people, [band]: v } })}
            hint={safe ? undefined : `${usd(CONFIG.bands[band].price_per_person)} a person a year for the P1 bundle · ${usd(CONFIG.bands[band].hourly_rate)}/hr`}
          />
        ))}
        <details className="group rounded-lg border border-line">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 px-3 py-2 text-sm text-fg-muted">
            <ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" /> Cost per person (optional, for the pitch)
          </summary>
          <div className="flex flex-col gap-2.5 px-3 pb-3">
            {BANDS.map((band) => {
              const cost = whole(form.cost[band]);
              const looks = cost !== null && cost > 0 ? bandForCost(cost) : band;
              return (
                <NumberField
                  key={band}
                  id={`cost-${band}`}
                  label={`${CONFIG.bands[band].label} loaded cost`}
                  placeholder={CONFIG.bands[band].default_loaded_cost.toLocaleString("en-US")}
                  value={form.cost[band]}
                  onChange={(v) => set({ cost: { ...form.cost, [band]: v } })}
                  hint={looks !== band && cost !== null ? <span className="text-warning">{`${usd(cost)} looks like ${CONFIG.bands[looks].label}`}</span> : undefined}
                />
              );
            })}
          </div>
        </details>
      </Section>

      <Section title="Implementations a year">
        <NumberField id="implementations" label="Implementations a year" value={form.implementations} placeholder="—" stepper
                     onChange={(implementations) => set({ implementations })} hint="Sets the complexity class. Until it's entered, results assume Standard." />  {/* prettier-ignore */}
      </Section>

      <Section title="Pricing option">
        <Segmented label="Pricing option" options={OPTIONS.map((o) => ({ ...o }))} value={form.option} onChange={(option) => set({ option })} className="h-9 w-full [&>button]:flex-1" />
      </Section>

      <Section title="Packages">
        <div className="flex flex-col gap-1">
          {PACKAGES.map((key) => {
            const checked = form.packages.includes(key);
            return (
              <label key={key} className={cn("flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-sm hover:bg-surface-raised", checked && "text-fg")}>
                <input
                  type="checkbox"
                  className="size-4 accent-(--ui-accent)"
                  checked={checked}
                  onChange={() => set({ packages: checked ? form.packages.filter((k) => k !== key) : [...form.packages, key] })}
                />
                <span className="flex-1">{CONFIG.packages[key].name}</span>
                {CONFIG.packages[key].in_bundle ? null : <Tag color="purple">Add-on</Tag>}
              </label>
            );
          })}
        </div>
      </Section>
    </div>
  );
}
