import { useQueryClient } from "@tanstack/react-query";
import { OctagonX } from "lucide-react";
import type { ReactNode } from "react";

import { getGetProspectOutreachQueryKey, useGetProspectOutreach } from "@/shared/api/generated/outreach/outreach";
import type { ProspectDetail } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { useRefreshProspects } from "@/features/prospects/useRefreshProspects";
import { AiSequenceCard } from "./AiSequenceCard";
import type { TouchChannel } from "./LogTouchDialog";
import { SequenceEnrollment } from "./SequenceEnrollment";

function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: string | null }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className={typeof value === "number" ? "text-lg font-semibold text-fg tabular-nums" : "truncate py-1 text-sm font-medium text-fg"}>{value}</div>
      {sub ? <div className="truncate text-xs text-fg-subtle">{sub}</div> : null}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold text-fg">{title}</h2>
      {children}
    </section>
  );
}

interface Props {
  prospect: ProspectDetail;
  now: Date;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string, initial?: string) => void;
}

/** Everything reaching this person: engagement, the sequence they're in, and their AI sequence in Instantly. */
export function OutreachTab({ prospect, now, onCallStep, onTouchStep }: Props) {
  const queryClient = useQueryClient();
  const refreshProspects = useRefreshProspects();
  const outreach = useGetProspectOutreach(prospect.id);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getGetProspectOutreachQueryKey(prospect.id) });
    refreshProspects(prospect.id);
  };

  if (outreach.isLoading) return <Skeleton className="h-48" />;
  if (outreach.error || !outreach.data) {
    return <ErrorState title="Outreach didn't load" action={<Button onClick={() => void outreach.refetch()}>Retry</Button>} />;
  }
  const o = outreach.data;
  const e = o.engagement;
  return (
    <div className="flex flex-col gap-6">
      {o.stop_reason ? (
        <p role="note" className="flex items-center gap-2 rounded-lg bg-warning-soft px-3 py-2 text-sm text-fg">
          <OctagonX aria-hidden className="size-4 text-warning" /> No more outreach to {prospect.name}: {o.stop_reason}. Sequences and launches are refused.
        </p>
      ) : null}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="Emails" value={e.emails_sent} sub={e.replies ? `${e.replies} replies` : null} />
        <Stat label="Opens" value={e.email_opens} sub={e.last_opened_at ? `last ${formatRelative(e.last_opened_at, now)}` : null} />
        <Stat label="Calls" value={e.calls} sub={`${e.connected_calls} connected`} />
        <Stat label="LinkedIn" value={e.linkedin_touches} />
        <Stat label="WhatsApp" value={e.whatsapp_touches} />
        <Stat label="Last touch" value={e.last_touch_at ? formatRelative(e.last_touch_at, now) : "Never"} />
      </div>
      <Section title="Sequence">
        <SequenceEnrollment prospectId={prospect.id} outreach={o} now={now} onChanged={refresh} onCallStep={onCallStep} onTouchStep={onTouchStep} />
      </Section>
      <Section title="AI sequence in Instantly">
        <AiSequenceCard prospect={prospect} outreach={o} now={now} onChanged={refresh} />
      </Section>
    </div>
  );
}
