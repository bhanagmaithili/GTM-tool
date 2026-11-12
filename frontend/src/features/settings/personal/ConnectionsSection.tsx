import { useQuery } from "@tanstack/react-query";
import { CalendarDays, Chrome, Mail, Plug, Send, Smartphone, type LucideIcon } from "lucide-react";
import { useState } from "react";

import { useGetMyWatchtowerCard } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { useGetMyMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { listPushDevices } from "@/shared/lib/push";
import { Skeleton } from "@/shared/ui";
import { NeverLogCard } from "@/features/settings/mailboxes/NeverLogCard";
import { CatchUpCard } from "@/features/settings/watchtower/CatchUpCard";
import { LinkedInHistoryCard } from "@/features/settings/watchtower/LinkedInHistoryCard";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { PHONES_KEY, connectors, nextStep, type ConnectorKey } from "./connections";
import { ConnectorRow } from "./ConnectorRow";
import { GoogleDetails } from "./GoogleDetails";
import { MyCallingCard } from "./MyCallingCard";
import { MyTimeZoneCard } from "./MyTimeZoneCard";
import { PhoneDetails } from "./PhoneDetails";
import { connectGoogle, useGmailSync } from "./useGmailSync";
import { useExtensionVersion } from "./useExtensionVersion";
import { oldExtensionToo } from "./watchtower";
import { WatchtowerDetails } from "./WatchtowerDetails";

const ICONS: Record<ConnectorKey, LucideIcon> = { google: Mail, calendar: CalendarDays, send: Send, phone: Smartphone, watchtower: Chrome };

const SCOPE_NOTES: Partial<Record<ConnectorKey, string>> = {
  calendar: "Part of your Google sign-in. If it says not allowed, reconnect once and tick the calendar box Google shows.",
  send: "Part of your Google sign-in. Mail goes from your own address and lands on the prospect's timeline straight away.",
};

function summary(ready: number, total: number, next: string | undefined): string {
  if (ready === total) return `All ${total} ready. Everything logs itself.`;
  return next ? `${ready} of ${total} ready. Next: ${next}.` : `${ready} of ${total} ready.`;
}

/** Everything the CRM is connected to for you, each with its state and the one thing that fixes it. */
export function ConnectionsSection({ me }: SectionProps) {
  const gmail = useGmailSync();
  const mailboxes = useGetMyMailboxes();
  const phones = useQuery({ queryKey: PHONES_KEY, queryFn: listPushDevices, staleTime: 60_000 });
  const watchtower = useGetMyWatchtowerCard({ query: { refetchInterval: 60_000 } });
  const marker = useExtensionVersion();
  const list = connectors({ sync: gmail.sync, mailboxes: mailboxes.data, phones: phones.data ? phones.data.length : phones.isError ? 0 : null, watchtower: watchtower.data });
  const next = nextStep(list);
  const ready = list.filter((connector) => connector.ready).length;
  // The first thing to fix starts open; after that, whatever the person opens.
  const [opened, setOpened] = useState<ConnectorKey | null | undefined>(undefined);
  const open = opened === undefined ? (next?.key ?? null) : opened;

  if (gmail.status.isLoading || mailboxes.isLoading) return <Skeleton className="h-80" />;
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Your connections"
        icon={<Plug aria-hidden className="size-4 text-fg-muted" />}
        description={summary(ready, list.length, next?.action?.label)}
      >
        <ul aria-label="Connections">
          {list.map((connector) => (
            <ConnectorRow
              key={connector.key}
              connector={connector}
              icon={ICONS[connector.key]}
              open={open === connector.key}
              onToggle={() => setOpened(open === connector.key ? null : connector.key)}
              onAction={() => (connector.action?.kind === "google" ? void connectGoogle() : setOpened(connector.key))}
            >
              {connector.key === "google" ? (
                <GoogleDetails sync={gmail.sync} mailboxes={mailboxes.data} syncing={gmail.syncing} onSyncNow={() => void gmail.syncNow()} />
              ) : connector.key === "phone" ? (
                <PhoneDetails />
              ) : connector.key === "watchtower" ? (
                <WatchtowerDetails card={watchtower.data} oldExtension={oldExtensionToo(marker, watchtower.data)} />
              ) : (
                <p className="text-sm text-fg-muted">{SCOPE_NOTES[connector.key]}</p>
              )}
            </ConnectorRow>
          ))}
        </ul>
      </SettingsCard>
      <CatchUpCard />
      <MyCallingCard />
      <MyTimeZoneCard />
      <LinkedInHistoryCard mineOnly={me.id} />
      <NeverLogCard everyone={false} canEdit />
    </div>
  );
}
