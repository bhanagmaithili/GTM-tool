import { Globe } from "lucide-react";

import { MeetingZonePicker } from "@/features/meetings/MeetingZonePicker";
import { useMeetingZone } from "@/features/meetings/useMeetingZone";
import { SettingsCard } from "../ui/SettingsCard";

/** The zone the Meetings page reads times and days in. Saved to the person, so it follows them to every device; the same choice is at the top of Meetings. */
export function MyTimeZoneCard() {
  const { zone, chosen, browser, setZone } = useMeetingZone();
  return (
    <SettingsCard title="Time zone for meetings" icon={<Globe aria-hidden className="size-4 text-fg-muted" />} tour="my-time-zone">
      <div className="flex flex-col gap-2 px-4 py-3 text-sm text-fg">
        <p>Meetings show their times, and group by day, in this time zone. Until you choose one it follows this device.</p>
        <MeetingZonePicker zone={zone} chosen={chosen} browser={browser} onChange={setZone} />
      </div>
    </SettingsCard>
  );
}
