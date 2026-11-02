import { BellRing, Linkedin, Mail, MessageCircle, PhoneCall, Settings2, Smartphone } from "lucide-react";

import { safeLinkedIn, telHref } from "@/features/prospects/links";
import { useReach } from "@/features/reach/reach";
import type { ProspectDetail } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Select, Tooltip } from "@/shared/ui";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { ringMyPhone, testMyPhone, whatsappHref } from "./dial";

export interface DialSettings {
  ringPhone: boolean;
  autoRecord: boolean;
  setRingPhone: (on: boolean) => void;
  setAutoRecord: (on: boolean) => void;
}

interface Props {
  prospect: ProspectDetail;
  phone: string;
  onPhone: (phone: string) => void;
  settings: DialSettings;
  onTouch: (channel: TouchChannel) => void;
  canTouch: boolean;
  /** Why they can't be called from here, when they can't. */
  callOff?: string | null;
}

/** Every way to reach them from one bar: this device's phone app, the rep's phone, email, LinkedIn and WhatsApp. */
export function DialBar({ prospect: p, phone, onPhone, settings, onTouch, canTouch, callOff }: Props) {
  const reach = useReach();
  const numbers = [...new Set([p.phone, ...p.additional_phones.map((extra) => extra.number)].filter((n): n is string => Boolean(n)))];
  const labels = new Map(p.additional_phones.map((extra) => [extra.number, extra.label]));
  const linkedin = safeLinkedIn(p.linkedin_url);
  const whatsapp = phone ? whatsappHref(phone) : null;

  const dial = () => {
    if (phone) window.location.href = telHref(phone);
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      {numbers.length > 1 ? (
        <Select aria-label="Number to call" value={phone} onChange={(event) => onPhone(event.target.value)} className="h-8 w-auto">
          {numbers.map((number) => (
            <option key={number} value={number}>
              {number}
              {number === p.phone ? " · primary" : labels.get(number) ? ` · ${labels.get(number)}` : ""}
            </option>
          ))}
        </Select>
      ) : (
        <span className="text-sm font-medium text-fg tabular-nums">{phone || "No phone number"}</span>
      )}
      <Tooltip content={callOff ?? "Dial with this device's phone app"}>
        <Button size="sm" variant="primary" data-tour="call-dial" disabled={!phone || Boolean(callOff)} onClick={dial}>
          <PhoneCall /> Dial
        </Button>
      </Tooltip>
      <Tooltip content={callOff ?? "Send the number to the Beacon app on your phone"}>
        <Button size="sm" disabled={!phone || Boolean(callOff)} onClick={() => void ringMyPhone(p.id, phone)}>
          <Smartphone /> Ring my phone
        </Button>
      </Tooltip>
      <Menu>
        <MenuTrigger asChild>
          <Button size="icon" variant="ghost" aria-label="Dial settings">
            <Settings2 />
          </Button>
        </MenuTrigger>
        <MenuContent align="start">
          <MenuLabel>When I start a call</MenuLabel>
          <MenuItem onSelect={() => settings.setRingPhone(!settings.ringPhone)}>
            <Smartphone /> {settings.ringPhone ? "Stop ringing" : "Ring"} my phone automatically
          </MenuItem>
          <MenuItem onSelect={() => settings.setAutoRecord(!settings.autoRecord)}>
            <BellRing /> {settings.autoRecord ? "Don't start" : "Start"} recording after 10 seconds
          </MenuItem>
          <MenuSeparator />
          <MenuItem onSelect={() => void testMyPhone()}>
            <Smartphone /> Send my phone a test notification
          </MenuItem>
        </MenuContent>
      </Menu>
      <span className="flex-1" />
      {p.email ? (
        <Button size="sm" variant="ghost" onClick={() => reach.email({ prospectId: p.id, name: p.name })}>
          <Mail /> Email
        </Button>
      ) : null}
      {linkedin ? (
        <Button size="icon" variant="ghost" aria-label="LinkedIn message" onClick={() => reach.linkedin({ prospectId: p.id, name: p.name })}>
          <Linkedin />
        </Button>
      ) : null}
      {whatsapp ? (
        <Button asChild size="icon" variant="ghost" aria-label="Open WhatsApp chat">
          <a href={whatsapp} target="_blank" rel="noreferrer">
            <MessageCircle />
          </a>
        </Button>
      ) : null}
      {canTouch ? (
        <Menu>
          <MenuTrigger asChild>
            <Button size="sm" variant="secondary">
              Log a touch
            </Button>
          </MenuTrigger>
          <MenuContent>
            <MenuItem onSelect={() => onTouch("email")}>
              <Mail /> Email
            </MenuItem>
            <MenuItem disabled={!linkedin} onSelect={() => onTouch("linkedin")}>
              <Linkedin /> LinkedIn
            </MenuItem>
            <MenuItem disabled={!p.phone} onSelect={() => onTouch("whatsapp")}>
              <MessageCircle /> WhatsApp
            </MenuItem>
          </MenuContent>
        </Menu>
      ) : null}
    </div>
  );
}
