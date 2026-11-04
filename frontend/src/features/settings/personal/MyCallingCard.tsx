import { PhoneCall } from "lucide-react";

import { useMyCalling } from "@/shared/api/generated/calling/calling";
import { Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { callingLine } from "./myCalling";

/** Read-only: an admin sets up each rep's Aircall user and number in Settings > Calling. */
export function MyCallingCard() {
  const mine = useMyCalling({ query: { retry: false } });
  if (!mine.data) return null;
  const line = callingLine(mine.data);
  return (
    <SettingsCard title="Calling" icon={<PhoneCall aria-hidden className="size-4 text-fg-muted" />} status={<Tag color={line.ready ? "green" : "amber"}>{line.ready ? "Ready" : "Not set up"}</Tag>} tour="my-calling">
      <p className="px-4 py-3 text-sm text-fg">{line.text}</p>
    </SettingsCard>
  );
}
