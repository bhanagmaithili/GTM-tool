import { Globe } from "lucide-react";
import { useMemo } from "react";

import { Select } from "@/shared/ui";
import { zoneName } from "./meetingTime";

const COMMON = ["America/Los_Angeles", "America/Denver", "America/Chicago", "America/New_York", "UTC", "Europe/London", "Europe/Berlin", "Asia/Dubai", "Asia/Kolkata", "Asia/Singapore", "Australia/Sydney"];
const BROWSER = "";

function allZones(): string[] {
  const supported = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf;
  return supported ? supported("timeZone") : COMMON;
}

/** Choose the time zone the Meetings page uses; "This device" follows the browser. */
export function MeetingZonePicker({ zone, chosen, browser, onChange }: { zone: string; chosen: string | null; browser: string; onChange: (zone: string | null) => void }) {
  const others = useMemo(() => allZones().filter((name) => !COMMON.includes(name)), []);
  const now = new Date();
  const label = (name: string) => `${name.replace(/_/g, " ")} (${zoneName(now, name)})`;
  return (
    <label className="flex items-center gap-1.5 text-sm text-fg-muted" data-tour="meetings-zone">
      <Globe aria-hidden className="size-4" />
      <span className="sr-only">Time zone</span>
      <Select aria-label="Time zone" value={chosen ?? BROWSER} onChange={(e) => onChange(e.target.value === BROWSER ? null : e.target.value)} className="h-8 w-56">
        <option value={BROWSER}>This device: {label(browser)}</option>
        <optgroup label="Common">
          {COMMON.map((name) => (
            <option key={name} value={name}>
              {label(name)}
            </option>
          ))}
        </optgroup>
        <optgroup label="All time zones">
          {others.map((name) => (
            <option key={name} value={name}>
              {label(name)}
            </option>
          ))}
        </optgroup>
      </Select>
      <span className="sr-only">Showing times in {zone}</span>
    </label>
  );
}
