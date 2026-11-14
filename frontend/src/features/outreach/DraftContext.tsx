import { RefreshCw } from "lucide-react";
import { useState } from "react";

import type { DraftCard, DraftDetail } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Field, Input, Popover, PopoverContent, PopoverTrigger, Skeleton } from "@/shared/ui";
import { EmailCheckBox } from "../prospects/EmailCheckBox";
import { FaqUsed } from "./FaqUsed";
import { roleLabel } from "./roleLabel";

const TOUCH_LABEL: Record<string, string> = { email: "Email", call: "Call", linkedin: "LinkedIn", whatsapp: "WhatsApp", sms: "Text" };

export function Context({ card, detail, readOnly, onChanged, onSkipped }: { card: DraftCard; detail: DraftDetail | null; readOnly: boolean; onChanged: () => void; onSkipped: () => void }) {
  const role = roleLabel(card.contact.buying_role);
  const check = card.contact.email_check;
  return (
    <div className="flex min-w-0 flex-col gap-3 text-xs text-fg-muted md:w-64 md:shrink-0">
      <div data-tour="draft-why">
        <p className="font-medium text-fg">Who</p>
        {role ? <p>{role}</p> : null}
        {card.contact.why_this_person ? <p className="mt-0.5 break-words text-fg">{card.contact.why_this_person}</p> : null}
        {card.contact.email ? <p className="mt-0.5 break-all">{card.contact.email}</p> : null}
        {(card.channel === "email" || card.channel === "reply_email") && card.contact.email && !card.contact.email_sendable && !check?.doubts?.length ? <p className="text-danger">Do not send: not graded A or B, or it bounced.</p> : null}
        {check ? <EmailCheckBox contactId={card.contact.id} check={check} sendable={card.contact.email_sendable} readOnly={readOnly} onChanged={onChanged} onSkipped={onSkipped} /> : null}
      </div>
      {card.goal ? (
        <div>
          <p className="font-medium text-fg">This step</p>
          <p className="break-words">{card.goal}</p>
          <p>{card.sequence_name}</p>
        </div>
      ) : null}
      <FaqUsed detail={detail} />
      {detail === null ? <Skeleton className="h-16" /> : null}
      {detail?.signals.length ? (
        <div>
          <p className="font-medium text-fg">Signals</p>
          <ul className="flex flex-col gap-0.5">
            {detail.signals.map((signal, index) => (
              <li key={index} className="break-words">
                {String(signal.detail ?? signal.type ?? "")}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {detail?.touches.length ? (
        <div>
          <p className="font-medium text-fg">Earlier touches</p>
          <ul className="flex flex-col gap-0.5">
            {detail.touches.map((touch, index) => (
              <li key={index} className="break-words">
                {TOUCH_LABEL[String(touch.channel)] ?? String(touch.channel)} {touch.direction === "in" ? "from them" : "from us"}
                {touch.date ? `, ${formatRelative(String(touch.date), new Date())}` : ""}
                {touch.subject ? `: ${String(touch.subject)}` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function Regenerate({ busy, onGo }: { busy: boolean; onGo: (instruction: string) => void }) {
  const [open, setOpen] = useState(false);
  const [instruction, setInstruction] = useState("");
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" disabled={busy}>
          <RefreshCw aria-hidden className="size-3.5" /> Regenerate
        </Button>
      </PopoverTrigger>
      <PopoverContent side="top" className="flex w-72 flex-col gap-2 p-3">
        <Field label="What should change?" hint="For example: shorter, or mention their TSIA talk.">
          <Input value={instruction} maxLength={1000} onChange={(event) => setInstruction(event.target.value)} />
        </Field>
        <Button
          size="sm"
          variant="primary"
          onClick={() => {
            setOpen(false);
            onGo(instruction);
            setInstruction("");
          }}
        >
          Rewrite it
        </Button>
      </PopoverContent>
    </Popover>
  );
}
