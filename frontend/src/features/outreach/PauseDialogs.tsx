import { useState } from "react";

import { pauseAllCampaigns, pauseCampaign, pauseCampaignsAtAccounts, resumeCampaign } from "@/shared/api/generated/outreach/outreach";
import type { PauseBody, PauseBodyReason } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";

const REASONS: { value: PauseBodyReason; label: string }[] = [
  { value: "replied_handling_personally", label: "Replied, handling it personally" },
  { value: "replied_not_now", label: "Replied: not now" },
  { value: "replied_not_interested", label: "Replied: not interested" },
  { value: "meeting_booked", label: "Meeting booked" },
  { value: "in_active_conversation_elsewhere", label: "In conversation elsewhere (call, LinkedIn, event)" },
  { value: "wrong_person", label: "Wrong person" },
  { value: "referred_to_someone_else", label: "Referred to someone else" },
  { value: "contact_left_company", label: "Left the company" },
  { value: "account_on_hold", label: "Account on hold" },
  { value: "do_not_contact", label: "Do not contact" },
  { value: "other", label: "Other" },
];
const MIN_COMMENT = 15;

interface PauseProps {
  /** One person's campaign, every running campaign on an account, or on several accounts picked on the Accounts list. */
  target: { enrollmentId: string; name: string } | { companyId: string; name: string } | { companyIds: string[]; name: string };
  onClose: () => void;
  onDone: (reason: PauseBodyReason) => void;
}

/** Both fields are required, so the button waits for them (spec 30.2). */
export function PauseCampaignDialog({ target, onClose, onDone }: PauseProps) {
  const [reason, setReason] = useState<PauseBodyReason | "">("");
  const [comment, setComment] = useState("");
  const [resumeOn, setResumeOn] = useState("");
  const [busy, setBusy] = useState(false);
  const left = MIN_COMMENT - comment.trim().length;
  const whole = "companyId" in target || "companyIds" in target;
  const submit = async () => {
    if (!reason) return;
    const body: PauseBody = { reason, comment: comment.trim(), ...(resumeOn ? { resume_on: resumeOn } : {}) };
    setBusy(true);
    try {
      if ("companyIds" in target) {
        const result = await pauseCampaignsAtAccounts({ ...body, ids: target.companyIds });
        const left = result.skipped ? `. ${result.skipped} left as they were: they aren't yours to change.` : "";
        toast.success(`${result.done === 1 ? "1 campaign" : `${result.done} campaigns`} paused at ${result.accounts === 1 ? "1 account" : `${result.accounts} accounts`}${left}`);
      } else if ("companyId" in target) {
        const result = await pauseAllCampaigns(target.companyId, body);
        toast.success(result.paused === 1 ? "1 campaign paused" : `${result.paused} campaigns paused`);
      } else {
        await pauseCampaign(target.enrollmentId, body);
        toast.success("Campaign paused");
      }
      onDone(reason);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't pause");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={whole ? `Pause all campaigns at ${target.name}?` : `Pause the campaign for ${target.name}?`}
      description="Nothing goes to them on any channel until it's resumed."
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={busy || !reason || left > 0} data-tour="pause-confirm" onClick={() => void submit()}>
            {whole ? "Pause all" : "Pause campaign"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Reason">
          <Select data-tour="pause-reason" value={reason} onChange={(event) => setReason(event.target.value as PauseBodyReason | "")}>
            <option value="">Choose a reason</option>
            {REASONS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="What happened" hint={left > 0 ? `${left} more ${left === 1 ? "character" : "characters"}` : undefined}>
          <Textarea data-tour="pause-comment" rows={3} value={comment} onChange={(event) => setComment(event.target.value)} />
        </Field>
        <Field label="Resume on (optional)">
          <Input type="date" value={resumeOn} onChange={(event) => setResumeOn(event.target.value)} />
        </Field>
      </div>
    </Dialog>
  );
}

export function ResumeCampaignDialog({ pauseId, name, onClose, onDone }: { pauseId: string; name: string; onClose: () => void; onDone: () => void }) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try {
      await resumeCampaign(pauseId, { comment: comment.trim() });
      toast.success("Campaign resumed");
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't resume");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title={`Resume the campaign for ${name}?`}
      description="What was held is written again with the latest context, and comes back for you to approve."
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={busy || !comment.trim()} data-tour="resume-confirm" onClick={() => void submit()}>
            Resume
          </Button>
        </>
      }
    >
      <Field label="Why it's starting again">
        <Textarea data-tour="resume-comment" rows={2} value={comment} onChange={(event) => setComment(event.target.value)} />
      </Field>
    </Dialog>
  );
}
