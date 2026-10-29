import { Calculator, ClipboardCopy, EyeOff, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";

import { Button, IconMark, Page, PageHeader, Switch, toast } from "@/shared/ui";
import { summary } from "./format";
import { BANDS, price, split, type Band, type PackageKey } from "./pricing";
import { EMPTY, PRESETS, whole, type Form } from "./form";
import { PricingInputs } from "./PricingInputs";
import { PricingResults } from "./PricingResults";

const SAFE_KEY = "pricing.safe_mode";

function readSafe(): boolean {
  try {
    return localStorage.getItem(SAFE_KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * The deal pricing calculator an AE keeps open on a discovery call: ranges to say out loud, exact fees for their eyes only,
 * and which pitch to lead with. Updates on every keystroke; nothing is saved, sent or logged.
 */
export function PricingPage() {
  const [form, setForm] = useState<Form>(EMPTY);
  const [safe, setSafe] = useState(readSafe);
  const people = useMemo(() => Object.fromEntries(BANDS.map((b) => [b, whole(form.people[b]) ?? 0])) as Record<Band, number>, [form.people]);
  const inputs = useMemo(
    () => ({
      people,
      loadedCost: Object.fromEntries(BANDS.map((b) => [b, whole(form.cost[b]) || null])) as Record<Band, number | null>,
      implementations: whole(form.implementations),
      option: form.option,
      packages: form.packages,
      hoursOverride: Object.fromEntries(Object.entries(form.overrides).map(([k, v]) => [k, whole(v ?? "") || null])) as Partial<Record<PackageKey, number | null>>,
    }),
    [people, form],
  );
  const result = useMemo(() => price(inputs), [inputs]);

  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }));
  // Quick entry fills the three bands, which stay editable.
  const setQuick = (patch: Partial<Form["quick"]>) =>
    setForm((f) => {
      const quick = { ...f.quick, ...patch };
      const total = whole(quick.total);
      if (!quick.on || total === null) return { ...f, quick };
      const shares = quick.preset === "custom" ? (Object.fromEntries(BANDS.map((b) => [b, whole(quick.custom[b]) ?? 0])) as Record<Band, number>) : PRESETS[quick.preset];
      const filled = split(total, shares);
      return { ...f, quick, people: Object.fromEntries(BANDS.map((b) => [b, String(filled[b])])) as Record<Band, string> };
    });
  const toggleSafe = (on: boolean) => {
    setSafe(on);
    try {
      localStorage.setItem(SAFE_KEY, on ? "1" : "0");
    } catch {
      // Private windows refuse storage; the toggle still works for this visit.
    }
  };
  const copy = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(summary(inputs, result));
      toast.success("Summary copied for your CRM notes");
    } catch {
      toast.error("Couldn't copy. Your browser blocked the clipboard.");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Calculator />
          </IconMark>
        }
        title="Pricing calculator"
        description="For you, not the client. Say the range out loud; the exact numbers are internal."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-sm text-fg">
              <EyeOff aria-hidden className="size-4 text-fg-muted" /> Safe mode
              <Switch checked={safe} onChange={toggleSafe} label="Safe mode: hide internal numbers" />
            </label>
            <Button size="sm" variant="secondary" onClick={() => void copy()} disabled={!result}>
              <ClipboardCopy /> Copy summary
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setForm(EMPTY)}>
              <RotateCcw /> New call
            </Button>
          </div>
        }
      />
      <div className="grid gap-6 px-4 py-5 md:px-6 lg:grid-cols-[minmax(18rem,24rem)_minmax(0,1fr)] lg:items-start">
        <PricingInputs form={form} safe={safe} set={set} setQuick={setQuick} />
        <div className="min-w-0 lg:sticky lg:top-4">
          {result ? (
            <PricingResults result={result} people={people} safe={safe} overrides={form.overrides} onOverride={(key, value) => set({ overrides: { ...form.overrides, [key]: value } })} />
          ) : (
            <div className="rounded-lg border border-dashed border-line px-4 py-10 text-center text-sm text-fg-muted">Enter team size</div>
          )}
        </div>
      </div>
    </Page>
  );
}

export default PricingPage;
