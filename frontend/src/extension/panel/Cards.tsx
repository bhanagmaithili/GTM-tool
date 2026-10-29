import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";

import { labelFor, statusColor, tierColor } from "@/features/accounts/labels";
import type { AccountOptions, CompanyCard, PersonRef } from "@/shared/api/generated/model";
import { Avatar, Button, Card, CardBody, CardHeader, KeyValue, Person, Tag } from "@/shared/ui";
import { CRM_URL } from "../config";
import { touch } from "./format";

export function OpenInCrm({ path, label = "Open in CRM" }: { path: string; label?: string }) {
  return (
    <Button asChild size="sm" variant="secondary">
      <a href={`${CRM_URL}${path}`} target="_blank" rel="noreferrer">
        {label} <ExternalLink />
      </a>
    </Button>
  );
}

/** A card as on the CRM's record pages: a header with the title and its action, then the body. */
export function Panel({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <Card>
      <CardHeader title={title} actions={actions} />
      <CardBody className="flex flex-col gap-3">{children}</CardBody>
    </Card>
  );
}

/** Label and value rows, as in the CRM's record side panel. */
export function Fields({ children }: { children: ReactNode }) {
  return <dl className="flex flex-col gap-0.5">{children}</dl>;
}

export function Owner({ person }: { person: PersonRef | null | undefined }) {
  return person ? <Person name={person.name} /> : <span className="text-fg-subtle">Unassigned</span>;
}

interface HeaderProps {
  name: string;
  subtitle: ReactNode;
  mark?: ReactNode;
  tags?: ReactNode;
  actions?: ReactNode;
}

/** The record at the top, as the CRM's prospect and account pages open: who or what it is, its tags, and its action. */
export function RecordHeader({ name, subtitle, mark, tags, actions }: HeaderProps) {
  return (
    <header className="flex items-start gap-3">
      {mark ?? <Avatar name={name} size="lg" />}
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-base font-semibold tracking-tight text-fg">{name}</h1>
        <p className="truncate text-sm text-fg-muted">{subtitle}</p>
        {tags ? <div className="mt-2 flex flex-wrap items-center gap-1.5">{tags}</div> : null}
      </div>
      {actions}
    </header>
  );
}

/** An account's fields: fit, status, deal, who works it and how recently. */
export function AccountFields({ card, options }: { card: CompanyCard; options: AccountOptions | undefined }) {
  const a = card.account;
  const others = card.team.filter((person) => person.id !== a.owner?.id && person.id !== a.sdr?.id);
  return (
    <Fields>
      <KeyValue label="ICP fit">{a.icp_tier ? <Tag color={tierColor(a.icp_tier)}>{labelFor(options?.tiers, a.icp_tier) ?? a.icp_tier}</Tag> : <span className="text-fg-subtle">Unscored</span>}</KeyValue>
      <KeyValue label="Status">{a.account_status ? <Tag color={statusColor(a.account_status)}>{labelFor(options?.statuses, a.account_status) ?? a.account_status}</Tag> : <span className="text-fg-subtle">No status</span>}</KeyValue>
      <KeyValue label="Deal">
        {card.deal ? (
          <a href={`${CRM_URL}/deals/${card.deal.id}`} target="_blank" rel="noreferrer" title={card.deal.name} className="hover:underline">
            <Tag color={card.deal.stage_group === "active" ? "green" : "gray"}>{card.deal.stage_label}</Tag>
          </a>
        ) : (
          <span className="text-fg-subtle">None yet</span>
        )}
      </KeyValue>
      <KeyValue label="AE">
        <Owner person={a.owner} />
      </KeyValue>
      <KeyValue label="SDR">
        <Owner person={a.sdr} />
      </KeyValue>
      {others.length ? <KeyValue label="Also working it">{others.map((person) => person.name).join(", ")}</KeyValue> : null}
      <KeyValue label="Prospects">{a.prospect_count}</KeyValue>
      <KeyValue label="Last touch">{touch(a.last_touch_at)}</KeyValue>
    </Fields>
  );
}

export function AccountPanel({ card, options }: { card: CompanyCard; options: AccountOptions | undefined }) {
  return (
    <Panel title={card.account.name} actions={<OpenInCrm path={`/accounts/${card.account.id}`} label="Open" />}>
      <AccountFields card={card} options={options} />
    </Panel>
  );
}
