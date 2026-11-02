import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useRefreshTouches } from "@/features/calls/useRefreshTouches";
import { safeLinkedIn } from "@/features/prospects/links";
import { useGetContactLinkedinSend, useGetMyLinkedinSend } from "@/shared/api/generated/linkedin-send/linkedin-send";
import { useGetProspect, useGetProspectReach } from "@/shared/api/generated/prospects/prospects";
import { useGetProspectSequences } from "@/shared/api/generated/sequences/sequences";
import { createActivity, saveLinkedInStatus } from "@/shared/api/legacyCalls";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Segmented, Textarea, toast } from "@/shared/ui";
import { GuardFooter } from "./GuardFooter";
import { MessageCheckBox } from "./MessageCheckBox";
import { useMessageCheck } from "./useMessageCheck";
import { useToneGate } from "./useToneGate";
import { CONNECT_LIMIT, messageRows, useCloseGuard, type LinkedInTarget } from "./reach";

type Kind = "sent" | "inmail" | "follow_up";

const KINDS: { value: Kind; label: string }[] = [
  { value: "sent", label: "Connection request" },
  { value: "inmail", label: "InMail" },
  { value: "follow_up", label: "Message" },
];
const WAITING = new Set(["approved", "picked"]);

const kindFrom = (initial: string | null | undefined, status: string | null | undefined): Kind => {
  if (initial === "sent" || initial === "inmail" || initial === "follow_up") return initial;
  return status === "inmail" ? "inmail" : status === "accepted" || status === "follow_up" ? "follow_up" : "sent";
};

/**
 * Type a LinkedIn message and take it across. The CRM has no way to send on LinkedIn, so it never says it did: you copy it, send it
 * there, and mark it sent. Watchtower only sends campaign steps a rep approved on Review & send.
 */
export function LinkedInDialog({ target, onClose }: { target: LinkedInTarget; onClose: () => void }) {
  const id = target.prospectId;
  const { data: me } = useMe();
  const prospect = useGetProspect(id);
  const reach = useGetProspectReach(id, { query: { staleTime: 30_000 } });
  const sequences = useGetProspectSequences(id, { query: { enabled: Boolean(target.taskId), staleTime: 30_000 } });
  const mine = useGetMyLinkedinSend({ query: { staleTime: 5 * 60_000 } });
  const sentBefore = useGetContactLinkedinSend(id, { query: { staleTime: 60_000 } });
  const refresh = useRefreshTouches();
  const p = prospect.data;
  const drafted = target.taskId ? (sequences.data?.current?.runs.find((run) => run.task_id === target.taskId)?.body ?? "") : "";
  const [typed, setTyped] = useState<string | null>(null);
  const [pickedKind, setKind] = useState<Kind | null>(null);
  const [copied, setCopied] = useState(false);
  const [saving, setSaving] = useState(false);
  const words = typed ?? drafted;
  const kind = pickedKind ?? kindFrom(target.initial, p?.linkedin_status);
  const guard = useCloseGuard(typed !== null && !copied && Boolean(typed.trim()), onClose);

  const readOnly = Boolean(me?.impersonated_by);
  const stopped = reach.data && !reach.data.linkedin.live ? reach.data.linkedin.reason : null;
  const profile = safeLinkedIn(p?.linkedin_url);
  const name = target.name ?? p?.name ?? "them";
  const reads = useMessageCheck(words, kind === "sent" ? "linkedin_connect" : "linkedin_message", id, !readOnly && !stopped);
  const held = Boolean(reads?.stops.length);
  const tone = useToneGate(kind === "sent" ? "linkedin_connect" : "linkedin_message", id);
  const waiting = sentBefore.data?.steps.some((step) => WAITING.has(step.status));

  const copyAndOpen = () => {
    setCopied(true);
    if (!words.trim()) return;
    // LinkedIn has to open from this press, so this doesn't hold it up: what it finds is here when they come back.
    void tone.pass(words);
    void navigator.clipboard?.writeText(words).then(
      () => toast.success("Copied", { description: "Paste it into LinkedIn, send it, then mark it sent here." }),
      () => toast.warning("It didn't copy, so copy it by hand"),
    );
  };

  const markSent = async () => {
    const label = KINDS.find((option) => option.value === kind)?.label ?? "LinkedIn";
    setSaving(true);
    try {
      await saveLinkedInStatus(id, kind, target.taskId ?? undefined);
      await createActivity({
        type: "linkedin",
        medium: "linkedin",
        source: "manual",
        content: words.trim() ? `${label}: ${words.trim()}` : label,
        contact_id: id,
        ...(target.dealId ? { deal_id: target.dealId } : {}),
        event_metadata: { linkedin_action: kind, logged_via: "manual" },
      });
      toast.success("LinkedIn message logged", { description: `You sent it on LinkedIn. It's on ${name}'s timeline.` });
      refresh({ prospectId: id, dealId: target.dealId });
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "It wasn't logged");
    } finally {
      setSaving(false);
    }
  };

  const footer = guard.asking ? (
    <GuardFooter onDiscard={guard.discard} onKeep={guard.keep} />
  ) : readOnly || stopped ? (
    <Button onClick={onClose}>Close</Button>
  ) : (
    <>
      <Button variant="ghost" className="mr-auto max-sm:hidden" onClick={guard.close}>
        Cancel
      </Button>
      {profile && held ? (
        <Button variant="primary" disabled>
          <Copy aria-hidden /> Copy and open in LinkedIn
        </Button>
      ) : profile ? (
        <Button asChild variant={copied ? "secondary" : "primary"}>
          <a href={profile} target="_blank" rel="noreferrer" onClick={copyAndOpen}>
            {words.trim() ? (
              <>
                <Copy aria-hidden /> Copy and open in LinkedIn
              </>
            ) : (
              "Open in LinkedIn"
            )}{" "}
            <ExternalLink aria-hidden />
          </a>
        </Button>
      ) : null}
      <Button variant={copied || !profile ? "primary" : "secondary"} loading={saving} onClick={() => void markSent()}>
        Mark sent
      </Button>
    </>
  );

  return (
    <Dialog open onOpenChange={(next) => !next && !saving && guard.close()} title={`LinkedIn message to ${name}`} description={readOnly ? "You're viewing as someone else, so this is read-only." : undefined} footer={footer}>
      {stopped ? (
        <p role="alert" className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
          {stopped} Nothing should go to them on LinkedIn.
        </p>
      ) : (
        <div className="flex flex-col gap-3 text-sm">
          <p className="rounded-md bg-surface-overlay px-3 py-2 text-fg">
            {mine.data?.on ? (
              <>
                Watchtower only sends campaign steps you approve on{" "}
                <Link to="/review-send" className="text-accent hover:underline">
                  Review &amp; send
                </Link>
                . This one goes by hand: copy it to LinkedIn, send it there, then mark it sent.
              </>
            ) : (
              "The CRM can't send on LinkedIn. Copy your message across, send it there, then mark it sent here."
            )}
          </p>
          {reach.data?.note ? <p className="rounded-md bg-surface-overlay px-3 py-2 text-fg-muted">{reach.data.note}</p> : null}
          {waiting ? <p className="rounded-md bg-warning-soft px-3 py-2 text-fg">Watchtower already has a message waiting for them. Sending this by hand too would reach them twice.</p> : null}
          {p && !profile ? <p className="text-fg-muted">There's no LinkedIn profile on file for them yet.</p> : null}
          <fieldset disabled={readOnly || saving} className="flex flex-col gap-3">
            <Segmented label="What you're sending" options={KINDS} value={kind} onChange={setKind} className="self-start" />
            <Field label="Message" hint={kind === "sent" ? `${words.length}/${CONNECT_LIMIT} for a connection request` : undefined}>
              <Textarea rows={messageRows(words, 7, 14)} value={words} onChange={(event) => setTyped(event.target.value)} />
            </Field>
          </fieldset>
          <MessageCheckBox check={reads} onTake={setTyped} tone={{ reading: tone.reading, flags: tone.shown(words)?.flags, note: tone.shown(words)?.note }} />
        </div>
      )}
    </Dialog>
  );
}
