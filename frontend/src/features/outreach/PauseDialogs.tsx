import { useState } from "react";

import { pauseForReview, resumeCampaign } from "@/shared/api/generated/outreach/outreach";
import type { PauseBody, PauseBodyReason } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { RepNotAFitDialog } from "@/features/accounts/RepNotAFitDialog";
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
  target: { enrollmentId: string; name: string; account?: { id: string; name: string } | null } | { companyId: string; name: string } | { companyIds: string[]; name: string };
  /** From a card's Pause account: the whole account is chosen to start with. */
  scope?: Scope;
  onClose: () => void;
  onDone: (reason: PauseBodyReason) => void;
}

type Scope = "person" | "account";

/**
 * Both fields are required, so the button waits for them (spec 30.2). From a card, it's this prospect or the whole account. Every pause
 * stops at once and goes to Annie's review (4 Nov 2026): approved, it stays paused; sent back, it carries on.
 */
export function PauseCampaignDialog({ target, scope: initialScope = "person", onClose, onDone }: PauseProps) {
  const account = "enrollmentId" in target ? target.account : null;
  const [scope, setScope] = useState<Scope>(account ? initialScope : "person");
  const [reason, setReason] = useState<PauseBodyReason | "">("");
  const [comment, setComment] = useState("");
  const [resumeOn, setResumeOn] = useState("");
  const [busy, setBusy] = useState(false);
  const [notFit, setNotFit] = useState(false);
  const left = MIN_COMMENT - comment.trim().length;
  const whole = "companyId" in target || "companyIds" in target || scope === "account";
  const name = scope === "account" && account ? account.name : target.name;
  const single = "companyId" in target ? { id: target.companyId, name: target.name } : scope === "account" && account ? account : null;
  const submit = async () => {
    if (!reason) return;
    const body: PauseBody = { reason, comment: comment.trim(), ...(resumeOn ? { resume_on: resumeOn } : {}) };
    setBusy(true);
    try {
      const companyIds = "companyIds" in target ? target.companyIds : "companyId" in target ? [target.companyId] : scope === "account" && account ? [account.id] : [];
      const result = await pauseForReview(companyIds.length ? { ...body, scope: "account", company_ids: companyIds } : { ...body, scope: "person", enrollment_ids: "enrollmentId" in target ? [target.enrollmentId] : [] });
      const paused = result.paused === 1 ? "1 campaign paused" : `${result.paused} campaigns paused`;
      const where = result.accounts > 1 ? ` at ${result.accounts} accounts` : "";
      const left = result.skipped.length ? `. ${result.skipped.length} left as they were.` : "";
      // The account is held too (10 Nov 2026): nothing new starts or is written for it, for any rep, until it's resumed.
      const held = result.held ? `${result.held === 1 ? "1 account" : `${result.held} accounts`} on hold${result.paused ? `, ${paused}` : ""}` : paused;
      const why = result.held ? (result.paused ? "Nothing new starts there for anyone until you resume it. " : "No campaign was running, so nothing new starts there for anyone until you resume. ") : "";
      toast.success(`${result.held ? held : paused}${where}${left}`, { description: `${why}${result.review_status === "pending" ? "It goes to Annie to review. Nothing goes meanwhile." : ""}`.trim() || undefined });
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
      title={whole ? `Pause all campaigns at ${name}?` : `Pause the campaign for ${name}?`}
      description="Nothing goes to them on any channel until it's resumed. Annie reviews every pause."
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
        {account ? (
          <Field label="Pause for">
            <Select data-tour="pause-scope" value={scope} onChange={(event) => setScope(event.target.value as Scope)}>
              <option value="person">Pause for this prospect</option>
              <option value="account">Pause for the whole account ({account.name})</option>
            </Select>
          </Field>
        ) : null}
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
        {/* If the real reason is that they aren't a fit, say so on the account instead (6 Nov 2026). */}
        {single ? (
          <p className="text-xs text-fg-muted">
            Not a fit for us? Marking the account not a fit is the better action.{" "}
            <button type="button" className="font-medium text-accent hover:underline" onClick={() => setNotFit(true)}>
              Mark not a fit
            </button>
          </p>
        ) : null}
        <Field label="What happened" hint={left > 0 ? `${left} more ${left === 1 ? "character" : "characters"}` : undefined}>
          <Textarea data-tour="pause-comment" rows={3} value={comment} onChange={(event) => setComment(event.target.value)} />
        </Field>
        <Field label="Resume on (optional)">
          <Input type="date" value={resumeOn} onChange={(event) => setResumeOn(event.target.value)} />
        </Field>
      </div>
      {notFit && single ? (
        <RepNotAFitDialog
          account={single}
          onClose={() => setNotFit(false)}
          onDone={() => {
            setNotFit(false);
            onClose();
          }}
        />
      ) : null}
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
