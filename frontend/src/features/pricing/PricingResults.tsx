import { Badge, Input, Tag, type BadgeTone } from "@/shared/ui";
import { fairUse, hours, mix, percent, perHour, range, setup, usd } from "./format";
import { CONFIG, type Band, type FloorStatus, type PackageKey, type PackageResult, type PricingResult } from "./pricing";

const FLOOR: Record<FloorStatus, { tone: BadgeTone; label: string }> = {
  ok: { tone: "success", label: "OK, no approval" },
  approval: { tone: "warning", label: "Needs deal desk approval" },
  not_allowed: { tone: "danger", label: "Not allowed: offer BYOM instead" },
};

function Internal({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-md bg-surface-raised px-3 py-2.5 text-sm">
      <span className="text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Internal</span>
      {children}
    </div>
  );
}

function Line({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="text-fg-muted">{label}</span>
      <span className="text-right font-medium text-fg tabular-nums">{children}</span>
    </div>
  );
}

interface CardProps {
  p: PackageResult;
  pitch: "Capacity" | "Hours";
  safe: boolean;
  override: string;
  onOverride: (key: PackageKey, value: string) => void;
}

function PackageCard({ p, pitch, safe, override, onOverride }: CardProps) {
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4" aria-label={p.name}>
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-fg">{p.name}</h3>
        {p.addOn ? <Tag color="purple">Add-on</Tag> : null}
        <Tag color={pitch === "Capacity" ? "teal" : "blue"} className="ml-auto">{`Pitch: ${pitch}`}</Tag>
      </header>
      <div>
        <div className="text-xs text-fg-muted">Range to quote</div>
        <div className="text-3xl font-semibold tracking-tight text-fg tabular-nums">{range(p.range)}</div>
      </div>
      <div className="text-sm">
        <span className="text-fg-muted">Setup, one-time: </span>
        <span className="font-medium text-fg tabular-nums">{setup(p.setup)}</span>
        <div className="text-xs text-fg-subtle">Never waived. Counts toward P1 setup on upgrade.</div>
      </div>
      {safe ? null : (
        <Internal>
          <Line label="Annual fee">
            {usd(p.annualFee)}
            {p.atMinimum ? <span className="ml-1 text-xs font-normal text-fg-muted">(minimum)</span> : null}
          </Line>
          <Line label="Fair-use limit">{fairUse(p)}</Line>
          {p.pricePerHour !== null ? (
            <>
              <Line label="Price per hour">{perHour(p.pricePerHour)}</Line>
              <Line label="Overage per hour">{perHour(p.overagePerHour ?? 0)}</Line>
              <Line label={`Top-up, ${CONFIG.topup.block_hours.toLocaleString("en-US")} hrs`}>{usd(p.topUpBlock ?? 0)}</Line>
              <Line label="Share of productive capacity">{`${percent(p.shareOfCapacity ?? 0)} (aim for 20–25%)`}</Line>
              <Line label="Hiring comparison">{`≈ ${p.extraPeople} more people`}</Line>
            </>
          ) : null}
          {p.alternatives ? <Line label="Also offer">{`Token ${usd(p.alternatives.token)} · BYOM ${usd(p.alternatives.byom)}`}</Line> : null}
          {p.includedHours !== null ? (
            <div className="mt-1 flex flex-col gap-1.5 border-t border-line-subtle pt-2">
              <label htmlFor={`override-${p.key}`} className="text-fg-muted">
                {`Include more hours (standard ${hours(p.standardHours)}; the fee stays the same)`}
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <Input id={`override-${p.key}`} type="number" inputMode="numeric" min={0} placeholder="Hours" value={override}
                       onChange={(e) => onOverride(p.key, e.target.value)} className="h-8 w-32 tabular-nums" />  {/* prettier-ignore */}
                {p.floor?.status === "ignored" ? <span className="text-xs text-warning">Override must be above the standard hours</span> : null}
                {p.floor && p.floor.status !== "ignored" ? <Badge tone={FLOOR[p.floor.status].tone}>{FLOOR[p.floor.status].label}</Badge> : null}
              </div>
            </div>
          ) : null}
        </Internal>
      )}
    </section>
  );
}

interface Props {
  result: PricingResult;
  people: Record<Band, number>;
  safe: boolean;
  overrides: Partial<Record<PackageKey, string>>;
  onOverride: (key: PackageKey, value: string) => void;
}

/** §6.2: the team strip, a card per package, then the bundle comparison. */
export function PricingResults({ result, people, safe, overrides, onOverride }: Props) {
  const t = result.team;
  const pitchLine =
    t.pitch === "Hours"
      ? `Lead with hours. Their people cost about ${perHour(t.clientCostPerHour)} against our ${perHour(t.ourRate)}.`
      : "Lead with capacity: add compute, not headcount. Don't quote a per-hour price. Show Token and BYOM options alongside.";
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1 rounded-lg border border-line bg-surface-raised px-4 py-3 text-sm">
        <p className="text-fg tabular-nums">
          {`Team: ${t.total} people (${mix(people)}) · `}
          {t.classAssumed ? "Class: assumed Standard" : `Ratio ${t.ratio?.toFixed(1)} → ${t.className}`}
          {` · Uplift ${t.uplift > 1 ? "yes" : "no"}`}
        </p>
        {safe ? null : <p className="text-fg-muted">{pitchLine}</p>}
      </div>
      {result.packages.length ? (
        result.packages.map((p) => <PackageCard key={p.key} p={p} pitch={t.pitch} safe={safe} override={overrides[p.key] ?? ""} onOverride={onOverride} />)
      ) : (
        <p className="text-sm text-fg-muted">Pick at least one package.</p>
      )}
      {result.bundle ? (
        <div className="flex flex-col gap-1 rounded-lg border border-dashed border-line px-4 py-3 text-sm">
          <p className="text-fg">
            P1 bundle for this team: <span className="font-semibold tabular-nums">{range(result.bundle.p1Range)}</span>
          </p>
          {result.bundle.separately && !safe ? (
            <p className="text-fg-muted">{`Bought separately: ${usd(result.bundle.separately.total)}, about ${result.bundle.separately.percentMore}% more than the bundle.`}</p>
          ) : null}
          {result.bundle.addOns.length ? <p className="text-fg-muted">{`Add-on, on top: ${result.bundle.addOns.map((k) => CONFIG.packages[k].name).join(", ")}`}</p> : null}
        </div>
      ) : null}
    </div>
  );
}
