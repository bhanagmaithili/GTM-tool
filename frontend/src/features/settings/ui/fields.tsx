import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import { Input, Select, Textarea } from "@/shared/ui";
import { clamp, onStep, parseEmails } from "../emails";

// A short list covering the team's offices; any saved zone stays selectable.
const ZONES = [
  "UTC",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
];

export function TimezoneSelect({ value, onChange, disabled, label }: { value: string; onChange: (zone: string) => void; disabled?: boolean; label: string }) {
  const browser = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zones = [...new Set([...ZONES, browser, value].filter(Boolean))];
  return (
    <Select aria-label={label} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} className="h-8 w-56">
      {zones.map((zone) => (
        <option key={zone} value={zone}>
          {zone.replace(/_/g, " ")}
        </option>
      ))}
    </Select>
  );
}

/** A time of day as hour and minute (the reports store them apart). */
export function TimeOfDay({
  hour,
  minute,
  onChange,
  disabled,
  label,
}: {
  hour: number;
  minute: number;
  onChange: (hour: number, minute: number) => void;
  disabled?: boolean;
  label: string;
}) {
  const value = `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
  return (
    <Input
      type="time"
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => {
        const [h, m] = event.target.value.split(":").map(Number);
        if (Number.isFinite(h) && Number.isFinite(m)) onChange(h, m);
      }}
      className="h-8 w-28"
    />
  );
}

const DAYS = [
  { key: "mon", label: "Mon" },
  { key: "tue", label: "Tue" },
  { key: "wed", label: "Wed" },
  { key: "thu", label: "Thu" },
  { key: "fri", label: "Fri" },
  { key: "sat", label: "Sat" },
  { key: "sun", label: "Sun" },
];

export function WeekdayPicker({ value, onChange, disabled, label }: { value: string[]; onChange: (days: string[]) => void; disabled?: boolean; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1">
      {DAYS.map((day) => {
        const on = value.includes(day.key);
        return (
          <button
            key={day.key}
            type="button"
            aria-pressed={on}
            disabled={disabled}
            onClick={() => onChange(on ? value.filter((d) => d !== day.key) : DAYS.map((d) => d.key).filter((d) => d === day.key || value.includes(d)))}
            className={cn(
              "h-7 w-10 rounded-md border text-xs transition-colors disabled:cursor-default",
              on ? "border-accent bg-accent/10 text-fg" : "border-line text-fg-muted hover:text-fg",
            )}
          >
            {day.label}
          </button>
        );
      })}
    </div>
  );
}

/** Addresses as a box people paste into; what isn't an address is named, and `valid` says whether the list can be saved. */
export function EmailListField({
  value,
  onChange,
  disabled,
  label,
  placeholder,
}: {
  value: string[];
  onChange: (emails: string[], valid: boolean) => void;
  disabled?: boolean;
  label: string;
  placeholder?: string;
}) {
  const [text, setText] = useState(value.join(", "));
  const [shown, setShown] = useState(value.join(","));
  // Follow a new value from outside (a discard, a reload) without fighting the typing.
  if (value.join(",") !== shown) {
    setShown(value.join(","));
    if (parseEmails(text).emails.join(",") !== value.join(",")) setText(value.join(", "));
  }
  const { invalid } = parseEmails(text);
  return (
    <div className="flex w-full flex-col gap-1 sm:w-96">
      <Textarea
        aria-label={label}
        value={text}
        rows={2}
        disabled={disabled}
        placeholder={placeholder ?? "name@beacon.li, another@beacon.li"}
        onChange={(event) => {
          setText(event.target.value);
          const parsed = parseEmails(event.target.value);
          setShown(parsed.emails.join(","));
          onChange(parsed.emails, parsed.invalid.length === 0);
        }}
        className="text-sm"
      />
      {invalid.length ? <span className="text-xs text-danger">{`Not an email address: ${invalid.join(", ")}`}</span> : null}
    </div>
  );
}

/**
 * A number within a range, with its unit beside it: whole numbers, or multiples of `step` (0.5 for half hours).
 * Out-of-range typing settles on the nearest allowed value when you leave the box; a box left as it was is never rewritten.
 */
export function NumberField({
  value,
  onChange,
  min,
  max,
  unit,
  disabled,
  label,
  step = 1,
}: {
  value: number;
  onChange: (n: number) => void;
  min: number;
  max: number;
  unit?: string;
  disabled?: boolean;
  label: string;
  step?: number;
}) {
  const [text, setText] = useState(String(value));
  const [shown, setShown] = useState(value);
  if (value !== shown) {
    setShown(value);
    setText(String(value));
  }
  return (
    <span className="inline-flex items-center gap-2">
      <Input
        type="number"
        aria-label={label}
        value={text}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onChange={(event) => {
          setText(event.target.value);
          const n = Number(event.target.value);
          if (event.target.value !== "" && onStep(n, step) && n >= min && n <= max) {
            setShown(n);
            onChange(n);
          }
        }}
        onBlur={() => {
          // Leaving a box untouched changes nothing: a stored value outside the range isn't rewritten by a click.
          if (text === String(value)) return;
          const n = clamp(text, min, max, value, step);
          setText(String(n));
          setShown(n);
          if (n !== value) onChange(n);
        }}
        className="h-8 w-24 tabular-nums"
      />
      {unit ? <span className="text-xs text-fg-muted">{unit}</span> : null}
    </span>
  );
}
