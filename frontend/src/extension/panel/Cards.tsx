import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";

import type { CompanyCard, ProspectListItem } from "@/shared/api/generated/model";
import { formatRelative, humanize } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { CRM_URL } from "../config";

const touch = (at: string | null | undefined) => (at ? `Last touch ${formatRelative(at)}` : "Never touched");

function OpenInCrm({ path }: { path: string }) {
  return (
    <a href={`${CRM_URL}${path}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
      Open in CRM <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

export function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

/** Who works it, said plainly: "AE Bhavya · SDR Dyuthith", or that nobody does yet. */
function Owners({ owner, sdr }: { owner: { name: string } | null; sdr: { name: string } | null }) {
  if (!owner && !sdr) return <p className="text-xs text-fg-muted">Nobody owns this yet</p>;
  return <p className="text-xs text-fg-muted">{[owner ? `AE ${owner.name}` : null, sdr ? `SDR ${sdr.name}` : null].filter(Boolean).join(" · ")}</p>;
}

export function ProspectSummary({ prospect: p, statusLabel, linkedinLabel }: { prospect: ProspectListItem; statusLabel?: string; linkedinLabel?: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div>
        <p className="text-sm font-semibold text-fg">{p.name}</p>
        <p className="text-xs text-fg-muted">{[p.title, p.account?.name].filter(Boolean).join(" · ") || "No title"}</p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {statusLabel ? <Tag color="blue">{statusLabel}</Tag> : null}
        {linkedinLabel ? <Tag color="teal">{`LinkedIn: ${linkedinLabel}`}</Tag> : null}
        {p.lead_origin === "marketing" ? <Tag color="purple">Marketing lead</Tag> : null}
      </div>
      <Owners owner={p.owner} sdr={p.sdr} />
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-fg-subtle">{touch(p.last_touch_at)}</span>
        <OpenInCrm path={`/prospects/${p.id}`} />
      </div>
    </div>
  );
}

export function AccountSummary({ card }: { card: CompanyCard }) {
  const a = card.account;
  const others = card.team.filter((person) => person.id !== a.owner?.id && person.id !== a.sdr?.id);
  return (
    <div className="flex flex-col gap-1.5">
      <div>
        <p className="text-sm font-semibold text-fg">{a.name}</p>
        <p className="text-xs text-fg-muted">{[a.domain_unresolved ? null : a.domain, a.industry].filter(Boolean).join(" · ")}</p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {a.icp_tier ? <Tag color={a.icp_tier === "hot" ? "red" : a.icp_tier === "warm" ? "orange" : "gray"}>{`ICP ${humanize(a.icp_tier)}`}</Tag> : null}
        {a.account_status ? <Tag color="blue">{humanize(a.account_status)}</Tag> : null}
        {card.deal ? (
          <a href={`${CRM_URL}/deals/${card.deal.id}`} target="_blank" rel="noreferrer" title={card.deal.name}>
            <Tag color={card.deal.stage_group === "active" ? "green" : "gray"}>{`Deal: ${card.deal.stage_label}`}</Tag>
          </a>
        ) : null}
        {a.shared || a.lead_origin === "marketing" ? <Tag color="purple">Marketing</Tag> : null}
      </div>
      <Owners owner={a.owner} sdr={a.sdr} />
      {others.length ? <p className="text-xs text-fg-muted">{`Also working it: ${others.map((person) => person.name).join(", ")}`}</p> : null}
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-fg-subtle">{`${a.prospect_count} ${a.prospect_count === 1 ? "prospect" : "prospects"} · ${touch(a.last_touch_at)}`}</span>
        <OpenInCrm path={`/accounts/${a.id}`} />
      </div>
    </div>
  );
}
