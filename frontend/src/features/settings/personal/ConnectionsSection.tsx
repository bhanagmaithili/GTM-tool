import { useQuery } from "@tanstack/react-query";
import { CalendarDays, Chrome, Mail, Plug, Send, Smartphone, type LucideIcon } from "lucide-react";
import { useState } from "react";

import { useGetMyMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { listPushDevices } from "@/shared/lib/push";
import { Skeleton } from "@/shared/ui";
import { NeverLogCard } from "@/features/settings/mailboxes/NeverLogCard";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { PHONES_KEY, connectors, nextStep, type ConnectorKey } from "./connections";
import { ConnectorRow } from "./ConnectorRow";
import { GoogleDetails } from "./GoogleDetails";
import { PhoneDetails } from "./PhoneDetails";
import { connectGoogle, useGmailSync } from "./useGmailSync";
import { useExtensionVersion } from "./useExtensionVersion";

const ICONS: Record<ConnectorKey, LucideIcon> = { google: Mail, calendar: CalendarDays, send: Send, phone: Smartphone, extension: Chrome };

const SCOPE_NOTES: Partial<Record<ConnectorKey, string>> = {
  calendar: "Part of your Google sign-in. If it says not allowed, reconnect once and tick the calendar box Google shows.",
  send: "Part of your Google sign-in. Mail goes from your own address and lands on the prospect's timeline straight away.",
};

function ExtensionDetails({ version }: { version: string | null }) {
  return (
    <div className="flex flex-col gap-2 text-sm text-fg-muted">
      {version ? (
        <p>{`Version ${version}. It signs in by itself whenever you're signed in here, so there's nothing to set up.`}</p>
      ) : (
        <p>Your admin adds it to everyone's Chrome from Google Workspace, and it signs in by itself from this page. Until then, ask your admin for it.</p>
      )}
      <ul className="list-disc pl-5 text-xs">
        <li>On a LinkedIn profile or company page: whether they're in the CRM and who works them.</li>
        <li>One tap logs a LinkedIn step: request sent, accepted, followed up, meeting booked.</li>
        <li>On any company's website or a job post: its account, and saving the page as a buying signal.</li>
      </ul>
    </div>
  );
}

/** Everything the CRM is connected to for you, each with its state and the one thing that fixes it. */
export function ConnectionsSection(_props: SectionProps) {
  const gmail = useGmailSync();
  const mailboxes = useGetMyMailboxes();
  const phones = useQuery({ queryKey: PHONES_KEY, queryFn: listPushDevices, staleTime: 60_000 });
  const extension = useExtensionVersion();
  const list = connectors({ sync: gmail.sync, mailboxes: mailboxes.data, phones: phones.data ? phones.data.length : phones.isError ? 0 : null, extension });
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
        description={next ? `${ready} of ${list.length} ready. Next: ${next.action?.label}.` : `All ${list.length} ready. Everything logs itself.`}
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
              ) : connector.key === "extension" ? (
                <ExtensionDetails version={extension} />
              ) : (
                <p className="text-sm text-fg-muted">{SCOPE_NOTES[connector.key]}</p>
              )}
            </ConnectorRow>
          ))}
        </ul>
      </SettingsCard>
      <NeverLogCard everyone={false} canEdit />
    </div>
  );
}
