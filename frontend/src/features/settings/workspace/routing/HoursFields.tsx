import type { WorkingHours } from "@/shared/api/generated/model";
import { TimeOfDay, TimezoneSelect, WeekdayPicker } from "@/features/settings/ui/fields";

function split(value: string): [number, number] {
  const [hour, minute] = value.split(":").map(Number);
  return [Number.isFinite(hour) ? hour : 9, Number.isFinite(minute) ? minute : 0];
}

const pad = (n: number) => String(n).padStart(2, "0");

/** A rep's working hours: when the pickup clock runs. A shift may run past midnight (US hours worked from India). */
export function HoursFields({ value, onChange, disabled, label }: { value: WorkingHours; onChange: (hours: WorkingHours) => void; disabled?: boolean; label: string }) {
  const [startHour, startMinute] = split(value.start);
  const [endHour, endMinute] = split(value.end);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <TimeOfDay label={`${label} start`} hour={startHour} minute={startMinute} disabled={disabled} onChange={(h, m) => onChange({ ...value, start: `${pad(h)}:${pad(m)}` })} />
      <span className="text-xs text-fg-muted">to</span>
      <TimeOfDay label={`${label} end`} hour={endHour} minute={endMinute} disabled={disabled} onChange={(h, m) => onChange({ ...value, end: `${pad(h)}:${pad(m)}` })} />
      <TimezoneSelect label={`${label} time zone`} value={value.timezone} disabled={disabled} onChange={(timezone) => onChange({ ...value, timezone })} />
      <WeekdayPicker label={`${label} days`} value={value.days} disabled={disabled} onChange={(days) => onChange({ ...value, days: days as WorkingHours["days"] })} />
      {value.end <= value.start ? <span className="text-xs text-fg-subtle">Ends the next morning</span> : null}
    </div>
  );
}
