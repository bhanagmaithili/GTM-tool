import { cn } from "@/shared/lib/cn";
import { compareOptions, dealTotal, OPTIONS } from "./deal";
import { hours, optionLabel, range, tokens, usd } from "./format";
import { CONFIG, type PricingInputs, type PricingOption, type PricingResult } from "./pricing";

interface Props {
  result: PricingResult;
  inputs: PricingInputs;
  safe: boolean;
  onOption: (option: PricingOption) => void;
}

/** Below the cards: the bundle comparison (§5.6), then (internal) the year-one total and the three options side by side. */
export function DealPanel({ result, inputs, safe, onOption }: Props) {
  const total = dealTotal(result.packages);
  const rows = safe ? [] : compareOptions(inputs);
  const names = (keys: string[]) => keys.map((k) => CONFIG.packages[k as keyof typeof CONFIG.packages].name).join(", ");
  return (
    <div className="flex flex-col gap-4">
      {result.bundle ? (
        <section className="flex flex-col gap-1 rounded-lg border border-dashed border-line px-4 py-3 text-sm" aria-label="Bundle comparison">
          <p className="text-fg">
            P1 bundle for this team: <span className="font-semibold tabular-nums">{range(result.bundle.p1Range)}</span>
          </p>
          {result.bundle.separately && !safe ? (
            <p className="text-fg-muted">{`Bought separately: ${usd(result.bundle.separately.total)}, about ${result.bundle.separately.percentMore}% more than the bundle.`}</p>
          ) : null}
          {result.bundle.addOns.length ? <p className="text-fg-muted">{`Add-on, on top: ${names(result.bundle.addOns)}`}</p> : null}
        </section>
      ) : null}

      {safe || !result.packages.length ? null : (
        <section className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4" aria-label="Year one">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-sm font-semibold text-fg">Year one, {optionLabel(inputs.option)}</h3>
            <span className="text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Internal</span>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <p className="text-xs text-fg-muted">Annual fees</p>
              <p className="text-lg font-semibold text-fg tabular-nums">{usd(total.annual)}</p>
            </div>
            <div>
              <p className="text-xs text-fg-muted">Setup, one-time</p>
              <p className="text-lg font-semibold text-fg tabular-nums">{total.setupLow === total.setupHigh ? usd(total.setupLow) : `${usd(total.setupLow)} – ${usd(total.setupHigh)}`}</p>
            </div>
            <div>
              <p className="text-xs text-fg-muted">Year one</p>
              <p className="text-lg font-semibold text-fg tabular-nums">
                {total.setupLow === total.setupHigh ? usd(total.annual + total.setupLow) : `${usd(total.annual + total.setupLow)} – ${usd(total.annual + total.setupHigh)}`}
              </p>
            </div>
          </div>
          <p className="text-xs text-fg-muted">
            {`Counts ${names(total.counted)}.`}
            {total.coveredByBundle.length ? ` ${names(total.coveredByBundle)} ${total.coveredByBundle.length === 1 ? "is" : "are"} already in the P1 bundle, so not added again.` : ""}
          </p>
        </section>
      )}

      {rows.length ? (
        <section className="flex min-w-0 flex-col gap-2 rounded-lg border border-line bg-surface p-4" aria-label="Options side by side">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-sm font-semibold text-fg">The three options side by side</h3>
            <span className="text-xs text-fg-muted">Click an option to switch to it</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[30rem] text-sm">
              <thead>
                <tr className="text-left text-xs text-fg-muted">
                  <th className="py-1.5 pr-3 font-medium">Package</th>
                  {OPTIONS.map((option) => (
                    <th key={option} className="px-2 py-1.5 text-right font-medium">
                      <button
                        type="button"
                        onClick={() => onOption(option)}
                        className={cn("rounded px-1.5 py-0.5 hover:bg-surface-hover", option === inputs.option && "bg-accent-soft font-semibold text-fg")}
                      >
                        {optionLabel(option)}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {rows.map((row) => (
                  <tr key={row.key}>
                    <td className="py-2 pr-3 text-fg">{row.name}</td>
                    {OPTIONS.map((option) => (
                      <td key={option} className={cn("px-2 py-2 text-right tabular-nums", option === inputs.option ? "font-semibold text-fg" : "text-fg-muted")}>
                        {usd(row.fees[option])}
                        <span className="block text-xs font-normal text-fg-subtle">
                          {option === "capacity" ? hours(row.hours) : option === "token" ? tokens(row.tokensBillions) : "No limit"}
                        </span>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-fg-subtle">Same setup fee under every option. BYOM: the client pays its own model costs.</p>
        </section>
      ) : null}
    </div>
  );
}
