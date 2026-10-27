import { Linkedin, Mail, Phone, Send } from "lucide-react";
import { useState } from "react";

import { addStepToInstantly } from "@/shared/api/legacyOutreach";
import { Button, toast } from "@/shared/ui";
import type { TouchChannel } from "./LogTouchDialog";

const LINKEDIN_OUTCOME: Record<string, string> = { dm: "sent", follow_up: "follow_up", inmail: "inmail" };

export interface StepLike {
  type: string;
  send_via?: string | null;
  linkedin_category?: string | null;
}

interface Props {
  step: StepLike;
  taskId: string;
  onCall: (taskId: string) => void;
  onTouch: (channel: TouchChannel, taskId: string, initial?: string) => void;
  onChanged: () => void;
  size?: "sm" | "md";
}

/** The one thing to do for a sequence step: call, log the email or LinkedIn touch, or hand it to Instantly. */
export function StepActionButton({ step, taskId, onCall, onTouch, onChanged, size = "sm" }: Props) {
  const [adding, setAdding] = useState(false);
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
  if (step.send_via === "instantly") {
    const add = async () => {
      setAdding(true);
      try {
        await addStepToInstantly(taskId);
        toast.success("Added to the Instantly campaign", { description: "The step completes when Instantly sends it." });
        onChanged();
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "Couldn't add them to the campaign");
      } finally {
        setAdding(false);
      }
    };
    return (
      <Button size={size} variant="primary" loading={adding} onClick={() => void add()}>
        <Send /> Add to Instantly
      </Button>
    );
  }
  return (
    <Button size={size} variant="primary" onClick={() => onTouch("email", taskId)}>
      <Mail /> Log the email
    </Button>
  );
}
