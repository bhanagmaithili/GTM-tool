import { ArrowLeft, ChevronRight, Copy, Flag, Handshake, Linkedin, Mail, MessageCircle, MoreHorizontal, Phone, Trash2, UserPlus } from "lucide-react";
import { Link } from "react-router-dom";

import type { ProspectDetail, ProspectOptions } from "@/shared/api/generated/model";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Avatar, Button, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Tag, toast, Tooltip } from "@/shared/ui";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { useChannelLabel } from "@/features/marketing/useChannels";
import { AskZippy } from "@/features/zippy/AskZippy";
import { LocalTime, OptionTag } from "./ProspectCells";
import { gmailCompose, safeLinkedIn, telHref } from "./links";
import { BuyingRoleTag, ProspectFlags } from "./ProspectFlags";

interface Props {
  prospect: ProspectDetail;
  options: ProspectOptions | undefined;
  canEdit: boolean;
  canCall: boolean;
  canAskForContacts: boolean;
  back: { to: string; label: string };
  accountHref: string | null;
  now: Date;
  onChangeStatus: () => void;
  onAskForContacts: () => void;
  onCall: () => void;
  onTouch: (channel: TouchChannel) => void;
  /** AEs, SDRs and admins: convert to a deal, and delete. */
  onConvert?: () => void;
  onDelete?: () => void;
}

/** Who they are, where they stand, and one click to call, email or message them. */
export function ProspectHeader({ prospect: p, options, canEdit, canCall, canAskForContacts, back, accountHref, now, onChangeStatus, onAskForContacts, onCall, onTouch, onConvert, onDelete }: Props) {
  const linkedin = safeLinkedIn(p.linkedin_url);
  const status = labelOf(options?.statuses, p.status);
  const channelName = useChannelLabel(p.lead_origin === "marketing");

  return (
    <header className="border-b border-line px-4 pt-3 pb-4 md:px-6">
      <nav aria-label="Breadcrumb" className="mb-3 flex min-w-0 items-center gap-1 text-sm text-fg-muted">
        <Link to={back.to} className="inline-flex min-w-0 items-center gap-1 rounded transition-colors duration-(--ui-duration-fast) hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <ArrowLeft className="size-3.5 shrink-0" /> <span className="truncate">{back.label}</span>
        </Link>
        <ChevronRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
        <span className="truncate text-fg">{p.name}</span>
      </nav>

      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <Avatar name={p.name} size="xl" />
        <div className="min-w-0 flex-1 basis-56">
          <h1 className="text-xl font-semibold tracking-tight text-fg">{p.name || "Unnamed prospect"}</h1>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm text-fg-muted">
            <span>{p.title ?? "No title"}</span>
            {p.account ? (
              <>
                <span aria-hidden>·</span>
                {accountHref ? (
                  <Link to={accountHref} className="text-fg hover:underline">
                    {p.account.name}
                  </Link>
                ) : (
                  <span className="text-fg">{p.account.name}</span>
                )}
              </>
            ) : null}
            {p.timezone ? (
              <>
                <span aria-hidden>·</span>
                <LocalTime timezone={p.timezone} now={now} />
              </>
            ) : null}
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {canEdit ? (
              <button type="button" onClick={onChangeStatus} className="rounded-[5px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Change status">
                <Tag color={colorOf(options?.statuses, p.status)} dot className="cursor-pointer transition-opacity duration-(--ui-duration-fast) hover:opacity-80">
                  {status ?? "Set status"}
                </Tag>
              </button>
            ) : p.status ? (
              <OptionTag options={options?.statuses} value={p.status} dot />
            ) : null}
            <BuyingRoleTag value={p.buying_role} />
            <ProspectFlags prospect={p} now={now} />
            {p.lead_origin === "marketing" ? <Tag color="green">Marketing{p.marketing_channel ? ` · ${channelName(p.marketing_channel)}` : ""}</Tag> : null}
            {p.events.slice(0, 3).map((event) => (
              <Tag key={event} color="purple">
                {event}
              </Tag>
            ))}
            {p.domain_mismatch ? (
              <Tooltip content="The email's domain isn't one of the account's domains. Check the prospect is on the right account.">
                <span>
                  <Tag color="amber">Check mapping</Tag>
                </span>
              </Tooltip>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {p.do_not_contact ? null : p.phone && canCall ? (
            <Button variant="primary" size="sm" onClick={onCall}>
              <Phone /> Call
            </Button>
          ) : p.phone ? (
            <Button asChild variant="primary" size="sm">
              <a href={telHref(p.phone)}>
                <Phone /> Call
              </a>
            </Button>
          ) : null}
          {p.email && !p.do_not_contact ? (
            <Button asChild size="sm">
              <a href={gmailCompose(p.email)} target="_blank" rel="noreferrer">
                <Mail /> Email
              </a>
            </Button>
          ) : null}
          {linkedin ? (
            <Button asChild size="icon" variant="secondary" aria-label="Open LinkedIn profile">
              <a href={linkedin} target="_blank" rel="noreferrer">
                <Linkedin />
              </a>
            </Button>
          ) : null}
          <AskZippy page={{ type: "prospect", id: p.id, label: p.name }} />
          {canEdit ? (
            <Button size="sm" onClick={onChangeStatus}>
              <Flag /> Status
            </Button>
          ) : null}
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="secondary" aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent>
              {canEdit ? (
                <>
                  <MenuItem onSelect={() => onTouch("email")}>
                    <Mail /> Log an email
                  </MenuItem>
                  <MenuItem disabled={!linkedin} onSelect={() => onTouch("linkedin")}>
                    <Linkedin /> Log a LinkedIn touch
                  </MenuItem>
                  <MenuItem disabled={!p.phone} onSelect={() => onTouch("whatsapp")}>
                    <MessageCircle /> Log a WhatsApp message
                  </MenuItem>
                  <MenuSeparator />
                </>
              ) : null}
              {canAskForContacts && p.account ? (
                <>
                  <MenuItem onSelect={onAskForContacts}>
                    <UserPlus /> Ask for more contacts at {p.account.name}
                  </MenuItem>
                  <MenuSeparator />
                </>
              ) : null}
              {onConvert ? (
                <MenuItem onSelect={onConvert}>
                  <Handshake /> Convert to deal
                </MenuItem>
              ) : null}
              <MenuItem onSelect={() => void navigator.clipboard.writeText(window.location.href.split("?")[0]).then(() => toast.success("Link copied"))}>
                <Copy /> Copy link
              </MenuItem>
              {onDelete ? (
                <>
                  <MenuSeparator />
                  <MenuItem onSelect={onDelete} className="text-danger">
                    <Trash2 /> Delete prospect
                  </MenuItem>
                </>
              ) : null}
            </MenuContent>
          </Menu>
        </div>
      </div>
    </header>
  );
}
