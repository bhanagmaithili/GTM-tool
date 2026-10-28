import { Clock, OctagonX } from "lucide-react";

import type { SendingSettings, SequenceSettings } from "@/shared/api/generated/model";
import { daysText, effectiveRules, joinWith } from "./rules";

/** The rules every step follows, always in view: when it sends, and what stops it. */
export function RulesCard({ own, workspace, onChange }: { own: SequenceSettings; workspace: SendingSettings | undefined; onChange?: () => void }) {
  const rules = effectiveRules(own, workspace);
  const stops = [
    rules.company ? "they or anyone at their company reply" : "they reply",
    "an email bounces",
    ...(rules.meeting ? ["a meeting is booked"] : []),
    ...(rules.deal ? ["a deal opens on their account"] : []),
    "they opt out or are marked do not contact",
  ];
  return (
    <section aria-label="Rules for every step" className="rounded-lg border border-line bg-surface-raised px-3.5 py-3 text-sm text-fg">
      <p className="flex items-start gap-2">
        <Clock aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-muted" />
        <span>
          Sends {daysText(rules.days)}, {rules.start}–{rules.end} in each person&apos;s time zone (the workspace&apos;s when theirs isn&apos;t known), skipping
          holidays.
        </span>
      </p>
      <p className="mt-1.5 flex items-start gap-2">
        <OctagonX aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-muted" />
        <span>Stops on its own when {joinWith(stops, "or")}. Pauses while they&apos;re out of office.</span>
      </p>
      {onChange ? (
        <button type="button" onClick={onChange} className="mt-2 ml-6 text-xs text-accent hover:underline">
          Change the hours or stop rules
        </button>
      ) : null}
    </section>
  );
}
