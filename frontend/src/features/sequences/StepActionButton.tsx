import { Check, Linkedin, MailCheck, MessageCircle, Phone } from "lucide-react";
import { useState } from "react";

import { setTaskStatus } from "@/shared/api/legacyWork";
import { Button, toast } from "@/shared/ui";
import type { TouchChannel } from "./LogTouchDialog";
import { ReviewEmailDialog } from "./ReviewEmailDialog";

// Older LinkedIn steps named the kind of touch; logging one starts from that outcome.
const LINKEDIN_OUTCOME: Record<string, string> = { dm: "sent", follow_up: "follow_up", inmail: "inmail" };

export interface StepLike {
  type: string;
  email_mode?: string | null;
  linkedin_category?: string | null;
}

interface Props {
  step: StepLike;
  taskId: string;
  /** Who the step is for; an email step opens their email to review. */
  prospectId?: string | null;
  onCall: (taskId: string) => void;
  onTouch: (channel: TouchChannel, taskId: string, initial?: string) => void;
  onChanged: () => void;
  size?: "xs" | "sm" | "md";
}

/** The one thing to do for a sequence step: call, log the LinkedIn or WhatsApp touch, mark a task done, or check an email and send it. */
export function StepActionButton({ step, taskId, prospectId, onCall, onTouch, onChanged, size = "sm" }: Props) {
  const [reviewing, setReviewing] = useState(false);
  const [completing, setCompleting] = useState(false);
  if (step.type === "call") {
    return (
      <Button size={size} variant="primary" onClick={() => onCall(taskId)}>
        <Phone /> Call now
      </Button>
    );
  }
  if (step.type === "linkedin") {
    return (
      <Button size={size} variant="primary" onClick={() => onTouch("linkedin", taskId, LINKEDIN_OUTCOME[step.linkedin_category ?? ""])}>
        <Linkedin /> Log LinkedIn
      </Button>
    );
  }
  if (step.type === "whatsapp") {
    return (
      <Button size={size} variant="primary" onClick={() => onTouch("whatsapp", taskId)}>
        <MessageCircle /> Log WhatsApp
      </Button>
    );
  }
  if (step.type === "task") {
    const complete = async () => {
      setCompleting(true);
      try {
        await setTaskStatus(taskId, "completed");
        toast.success("Done", { description: "The next step in their sequence is on its way." });
        onChanged();
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "It wasn't marked done");
      } finally {
        setCompleting(false);
      }
    };
    return (
      <Button size={size} variant="primary" loading={completing} onClick={() => void complete()}>
        <Check /> Mark done
      </Button>
    );
  }
  if (step.type === "email" && prospectId) {
    return (
      <>
        <Button size={size} variant="primary" onClick={() => setReviewing(true)}>
          <MailCheck /> Review email
        </Button>
        {reviewing ? (
          <ReviewEmailDialog
            prospectId={prospectId}
            taskId={taskId}
            onClose={() => {
              setReviewing(false);
              onChanged();
            }}
          />
        ) : null}
      </>
    );
  }
  // An Instantly hand-off or an automatic email happens on its own.
  return null;
}
