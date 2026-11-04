import { PhoneCall } from "lucide-react";

import { useMyCalling } from "@/shared/api/generated/calling/calling";
import { Button, Tag } from "@/shared/ui";
import { setDockHidden, useDockHidden } from "@/features/calls/dock/dockPref";
import { SettingsCard } from "../ui/SettingsCard";
import { callingLine } from "./myCalling";

/** Read-only: an admin sets up each rep's Aircall user and number in Settings > Calling. The rep only shows or hides the docked phone. */
export function MyCallingCard() {
  const mine = useMyCalling({ query: { retry: false } });
  const hidden = useDockHidden();
  if (!mine.data) return null;
  const line = callingLine(mine.data, hidden);
  const show = line.ready && hidden ? <Button size="sm" variant="secondary" onClick={() => setDockHidden(false)}>Show the Aircall phone</Button> : undefined;
  return (
    <SettingsCard title="Calling" icon={<PhoneCall aria-hidden className="size-4 text-fg-muted" />} status={<Tag color={line.ready ? "green" : "amber"}>{line.ready ? "Ready" : "Not set up"}</Tag>} actions={show} tour="my-calling">
      <p className="px-4 py-3 text-sm text-fg">{line.text}</p>
    </SettingsCard>
  );
}
