import { CircleCheck, Mail, Phone, UserPlus } from "lucide-react";

import { snoozeOptions } from "@/features/inbox/snooze";
import { gmailCompose } from "@/features/prospects/links";
import { Button, MenuItem, MenuLabel, MenuSeparator } from "@/shared/ui";
import type { ItemOf } from "../types";
import { NextStepButton } from "./DealInputs";
import { dealHref } from "./rowText";
import { MenuLink, PrimaryLink, type RowContext, type RowParts } from "./shared";

const hoursBetween = (from: Date, to: Date) => Math.max(1, Math.round(Math.abs(to.getTime() - from.getTime()) / 3_600_000));

function newLeadParts(item: ItemOf<"new_lead">, ctx: RowContext): RowParts {
  const lead = item.source;
  const count = lead.prospects.length;
  const channel = ctx.channelLabel(lead.channel);
  const due = new Date(lead.due_at);
  const first = lead.prospects.find((person) => person.phone);
  const mail = lead.prospects.find((person) => person.email);
  return {
    kind: "new_lead",
    mark: <UserPlus />,
    title: [lead.account.name, channel, `${count} ${count === 1 ? "person" : "people"}`].filter(Boolean).join(" · "),
    href: `/accounts/${lead.account.id}`,
    subtitle: item.overdue ? `${hoursBetween(due, ctx.now)}h past the 24-hour pickup` : `${hoursBetween(ctx.now, due)}h left of the 24-hour pickup`,
    primary: (ink) =>
      first ? (
        <Button size="sm" variant={ink} onClick={() => ctx.call({ prospectId: first.id, name: first.name, phone: first.phone })}>
          <Phone /> Call {first.name.split(" ")[0]}
        </Button>
      ) : mail?.email ? (
        <Button asChild size="sm" variant={ink}>
          <a href={gmailCompose(mail.email)} target="_blank" rel="noreferrer">
            <Mail /> Email {mail.name.split(" ")[0]}
          </a>
        </Button>
      ) : (
        <PrimaryLink to={`/accounts/${lead.account.id}`} ink={ink}>
          Open
        </PrimaryLink>
      ),
    menu: (
      <>
        <MenuLink to={`/accounts/${lead.account.id}`}>Open account</MenuLink>
        {lead.prospects.length ? <MenuSeparator /> : null}
        {lead.prospects.map((person) => (
          <MenuLink key={person.id} to={`/prospects/${person.id}`}>
            {person.name}
          </MenuLink>
        ))}
      </>
    ),
    label: `New lead ${lead.account.name}, ${count} ${count === 1 ? "person" : "people"}`,
  };
}

function updateAskedParts(item: ItemOf<"update_asked">, ctx: RowContext): RowParts {
  const bell = item.source;
  const dealId = item.dealId ?? "";
  const dealName = bell.record?.name ?? "this deal";
  return {
    kind: "update_asked",
    mark: <CircleCheck />,
    title: bell.title,
    href: dealHref(dealId),
    subtitle: bell.body ?? undefined,
    primary: (ink) => <NextStepButton dealId={dealId} dealName={dealName} ink={ink} onSaved={() => ctx.inbox.done.mutate(bell.id)} />,
    menu: (
      <>
        <MenuLink to={dealHref(dealId)}>Open deal</MenuLink>
        <MenuItem onSelect={() => ctx.inbox.done.mutate(bell.id)}>Done</MenuItem>
      </>
    ),
    label: bell.title,
  };
}

function inboxParts(item: ItemOf<"inbox">, ctx: RowContext): RowParts {
  const bell = item.source;
  return {
    kind: "inbox",
    mark: <CircleCheck />,
    title: bell.title,
    subtitle: bell.body ?? undefined,
    primary: (ink) =>
      bell.can_accept ? (
        <Button size="sm" variant={ink} loading={ctx.inbox.accept.isPending} onClick={() => ctx.inbox.accept.mutate(bell.id)}>
          Create deal
        </Button>
      ) : bell.link ? (
        <Button size="sm" variant={ink} onClick={() => ctx.inbox.open(bell)}>
          Open
        </Button>
      ) : (
        <Button size="sm" variant={ink} onClick={() => ctx.inbox.done.mutate(bell.id)}>
          Done
        </Button>
      ),
    menu: (
      <>
        {bell.can_accept || bell.link ? <MenuItem onSelect={() => ctx.inbox.done.mutate(bell.id)}>Done</MenuItem> : null}
        <MenuLabel>Bring it back</MenuLabel>
        {snoozeOptions(ctx.now).map((option) => (
          <MenuItem key={option.label} onSelect={() => ctx.inbox.snooze.mutate({ id: bell.id, until: option.until })}>
            {option.label}
          </MenuItem>
        ))}
      </>
    ),
    label: bell.title,
  };
}

export function otherParts(item: ItemOf<"new_lead" | "update_asked" | "inbox">, ctx: RowContext): RowParts {
  if (item.kind === "new_lead") return newLeadParts(item, ctx);
  if (item.kind === "update_asked") return updateAskedParts(item, ctx);
  return inboxParts(item, ctx);
}
