import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";

import { safeLinkedIn, gmailCompose } from "@/features/prospects/links";
import { useRefreshTouches } from "@/features/calls/useRefreshTouches";
import { sequenceStatusAfterEmail } from "@/features/calls/callRules";
import { whatsappHref } from "@/features/calls/dial";
import { useGetCallOptions } from "@/shared/api/generated/calls/calls";
import { useGetProspectSequences } from "@/shared/api/generated/sequences/sequences";
import { createActivity, saveEmailLog, saveLinkedInStatus } from "@/shared/api/legacyCalls";
import { setTaskStatus } from "@/shared/api/legacyWork";
import { cn } from "@/shared/lib/cn";
import { labelOf } from "@/shared/lib/picklists";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";

export type TouchChannel = "linkedin" | "email" | "whatsapp";

export interface TouchProspect {
  id: string;
  name: string;
  email: string | null;
  phone: string | null;
  linkedin_url: string | null;
  sequence_status: string | null;
  linkedin_status: string | null;
}

const CHANNEL_NAMES: Record<TouchChannel, string> = { linkedin: "LinkedIn touch", email: "Email", whatsapp: "WhatsApp" };
const TITLES: Record<TouchChannel, string> = { linkedin: "Log a LinkedIn touch", email: "Log an email", whatsapp: "Log a WhatsApp message" };

interface Props {
  channel: TouchChannel | null;
  prospect: TouchProspect;
  onClose: () => void;
  dealId?: string;
  /** Opened from a sequence step: logging completes it and schedules the next. */
  cadenceTaskId?: string;
  /** Preselected outcome, e.g. the step's LinkedIn category. */
  initial?: string;
}

/** Log a touch made outside the CRM, so the prospect's progress, sequence and reports see it. It sends nothing: writing to someone is features/reach. */
export function LogTouchDialog({ channel, prospect, onClose, dealId, cadenceTaskId, initial }: Props) {
  const { data: options } = useGetCallOptions({ query: { staleTime: 5 * 60_000 } });
  const sequences = useGetProspectSequences(prospect.id, { query: { enabled: channel !== null, staleTime: 30_000 } });
  const refresh = useRefreshTouches();
  const choices = channel === "linkedin" ? options?.linkedin_outcomes : channel === "email" ? options?.email_outcomes : options?.whatsapp_outcomes;
  const fallback = channel === "linkedin" && prospect.linkedin_status && prospect.linkedin_status !== "none" ? prospect.linkedin_status : "sent";
  const [picked, setPicked] = useState<string | null>(null);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const outcome = picked ?? initial ?? fallback;
  if (!channel) return null;

  const close = () => {
    setPicked(null);
    setNotes("");
    onClose();
  };
  const label = labelOf(choices, outcome) ?? outcome;
  const text = notes.trim() ? `${label}: ${notes.trim()}` : label;

  const save = async () => {
    setSaving(true);
    try {
      if (channel === "linkedin") {
        await saveLinkedInStatus(prospect.id, outcome, cadenceTaskId);
        await createActivity({
          type: "linkedin",
          medium: "linkedin",
          source: "manual",
          content: text,
          contact_id: prospect.id,
          ...(dealId ? { deal_id: dealId } : {}),
          event_metadata: { linkedin_action: outcome, logged_via: "manual" },
        });
      } else if (channel === "email") {
        const now = new Date().toISOString();
        const count = (sequences.data?.manual_email?.count ?? 0) + 1;
        await saveEmailLog(prospect.id, { status: outcome, last_at: now, count }, sequenceStatusAfterEmail(outcome, prospect.sequence_status), cadenceTaskId);
        await createActivity({
          type: "email",
          source: "manual",
          content: `${text} (${prospect.name})`,
          contact_id: prospect.id,
          ...(dealId ? { deal_id: dealId } : {}),
          event_metadata: { event_type: "manual_email_logged", email_status: outcome, logged_at: now },
        }).catch(() => toast.warning("The email is logged, but its timeline entry didn't save"));
      } else {
        await createActivity({
          type: "whatsapp",
          medium: "whatsapp",
          source: "manual",
          content: `WhatsApp: ${text}`,
          contact_id: prospect.id,
          ...(dealId ? { deal_id: dealId } : {}),
          event_metadata: { whatsapp_outcome: outcome, logged_via: "manual" },
        });
        // A WhatsApp step finishes when its message is logged.
        if (cadenceTaskId) await setTaskStatus(cadenceTaskId, "completed");
      }
      toast.success(`${CHANNEL_NAMES[channel]} logged: ${label}`, { description: prospect.name });
      refresh({ prospectId: prospect.id, dealId });
      close();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The touch didn't save");
    } finally {
      setSaving(false);
    }
  };

  const linkedin = safeLinkedIn(prospect.linkedin_url);
  const whatsapp = prospect.phone ? whatsappHref(prospect.phone) : null;
  // The step's own message, filled in for them, to copy.
  const drafted = cadenceTaskId ? sequences.data?.current?.runs.find((run) => run.task_id === cadenceTaskId)?.body : null;
  const open = channel === "linkedin" ? linkedin : channel === "email" ? (prospect.email ? gmailCompose(prospect.email) : null) : whatsapp;
  const openLabel = channel === "linkedin" ? "Open in LinkedIn" : channel === "email" ? "Open in Gmail" : "Open the WhatsApp chat";

  return (
    <Dialog
      open
      onOpenChange={(next) => !next && close()}
      title={TITLES[channel]}
      description={prospect.name}
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            Log it
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        <p className="text-fg-muted">This records something you already did. Nothing goes to them.</p>
        {open ? (
          <a href={open} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 self-start text-accent hover:underline">
            {openLabel} <ExternalLink aria-hidden className="size-3.5" />
          </a>
        ) : null}
        <div role="radiogroup" aria-label="What happened" className="grid grid-cols-2 gap-1.5">
          {choices?.map((choice) => {
            const active = choice.value === outcome;
            return (
              <button
                key={choice.value}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => setPicked(choice.value)}
                className={cn(
                  "flex flex-col items-start rounded-md border px-2.5 py-1.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  active ? "border-accent bg-accent-soft" : "border-line hover:border-fg-subtle",
                )}
              >
                <span className="font-medium text-fg">{choice.label}</span>
                {choice.hint ? <span className="text-xs text-fg-muted">{choice.hint}</span> : null}
              </button>
            );
          })}
        </div>
        {drafted ? (
          <div className="rounded-md border border-line bg-surface-raised p-2.5">
            <div className="mb-1 flex items-center justify-between text-xs text-fg-muted">
              From the sequence step (change it as you like)
              <button type="button" className="inline-flex items-center gap-1 hover:text-fg" onClick={() => void navigator.clipboard.writeText(drafted).then(() => toast.success("Message copied"))}>
                <Copy className="size-3" /> Copy
              </button>
            </div>
            <p className="whitespace-pre-wrap text-fg">{drafted}</p>
          </div>
        ) : null}
        {channel === "email" ? (
          <p className="text-fg-muted">Emails from your connected Gmail, and the ones sequences send, log themselves. Log it here only if you sent it some other way.</p>
        ) : null}
        <Field label="Notes (optional)">
          <Textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="What you sent, what they said" />
        </Field>
      </div>
    </Dialog>
  );
}
