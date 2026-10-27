import { BellRing, Linkedin, Mail, MessageCircle, Phone, PhoneCall, Settings2, Smartphone } from "lucide-react";
import { useState } from "react";

import { gmailCompose, safeLinkedIn, telHref } from "@/features/prospects/links";
import type { ProspectDetail } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Select, Tooltip } from "@/shared/ui";
import type { TouchChannel } from "@/features/outreach/LogTouchDialog";
import { aircallEnabled, dialAircall, ringMyPhone, setAircallEnabled, testMyPhone, whatsappHref } from "./dial";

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
}

/** Every way to reach them from one bar: the softphone, the rep's phone, email, LinkedIn and WhatsApp. */
export function DialBar({ prospect: p, phone, onPhone, settings, onTouch, canTouch }: Props) {
  const [softphone, setSoftphone] = useState(aircallEnabled);
  const numbers = [...new Set([p.phone, ...p.additional_phones.map((extra) => extra.number)].filter((n): n is string => Boolean(n)))];
  const labels = new Map(p.additional_phones.map((extra) => [extra.number, extra.label]));
  const linkedin = safeLinkedIn(p.linkedin_url);
  const whatsapp = phone ? whatsappHref(phone) : null;

  const dial = () => {
    if (!phone) return;
    if (!dialAircall(phone, p.name)) window.location.href = telHref(phone);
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
      <Tooltip content={softphone ? "Dial in the Aircall softphone" : "Dial with this device's phone app"}>
        <Button size="sm" variant="primary" disabled={!phone} onClick={dial}>
          <PhoneCall /> {softphone ? "Dial in Aircall" : "Dial"}
        </Button>
      </Tooltip>
      <Tooltip content="Send the number to the Beacon app on your phone">
        <Button size="sm" disabled={!phone} onClick={() => void ringMyPhone(p.id, phone)}>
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
          <MenuItem
            onSelect={() => {
              setAircallEnabled(!softphone);
              setSoftphone(!softphone);
            }}
          >
            <Phone /> {softphone ? "Turn off" : "Turn on"} the Aircall softphone
          </MenuItem>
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
        <Button asChild size="sm" variant="ghost">
          <a href={gmailCompose(p.email)} target="_blank" rel="noreferrer">
            <Mail /> Email
          </a>
        </Button>
      ) : null}
      {linkedin ? (
        <Button asChild size="icon" variant="ghost" aria-label="Open LinkedIn profile">
          <a href={linkedin} target="_blank" rel="noreferrer">
            <Linkedin />
          </a>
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
