import { Check } from "lucide-react";

import { cn } from "@/shared/lib/cn";
import { Segmented } from "@/shared/ui";
import { AUDIENCES, toggleAudience, type Audience } from "./knowledge";

/** Whose Zippy reads a source: everyone's, or only some roles'. */
export function AudiencePicker({ value, onChange, disabled }: { value: Audience[]; onChange: (value: Audience[]) => void; disabled?: boolean }) {
  return (
    <fieldset className="flex flex-col gap-1.5" disabled={disabled}>
      <legend className="text-xs font-medium text-fg-muted">Who it's for</legend>
      <div className="flex flex-wrap gap-1.5">
        {AUDIENCES.map((option) => {
          const on = value.includes(option.value);
          return (
            <button
              key={option.value}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(toggleAudience(value, option.value))}
              className={cn(
                "inline-flex h-7 items-center gap-1 rounded-md border px-2 text-xs transition-colors disabled:opacity-60",
                on ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg",
              )}
            >
              {on ? <Check aria-hidden className="size-3" /> : null}
              {option.label}
            </button>
          );
        })}
      </div>
      <p className="text-xs text-fg-subtle">Leadership (admins and whoever manages the team) reads everything.</p>
    </fieldset>
  );
}

/** Whether Zippy keeps a source in mind on every answer, or only searches it. */
export function ModePicker({ value, onChange, disabled }: { value: "always" | "lookup"; onChange: (value: "always" | "lookup") => void; disabled?: boolean }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-fg-muted">How Zippy uses it</span>
      <Segmented
        label="How Zippy uses it"
        disabled={disabled}
        options={[
          { value: "lookup", label: "Look up when relevant" },
          { value: "always", label: "Always in mind" },
        ]}
        value={value}
        onChange={onChange}
      />
      <p className="text-xs text-fg-subtle">
        {value === "always"
          ? "Its notes go into what Zippy reads before every answer: for the rules reps must always follow. Keep these few."
          : "Zippy searches it when a question needs it: for manuals, battlecards and scripts."}
      </p>
    </div>
  );
}
