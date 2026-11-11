import { Users } from "lucide-react";

import type { BacklogRow, ThinAccount } from "@/shared/api/generated/model";
import { Badge, Button, Tag } from "@/shared/ui";
import { CollapsibleCard } from "./CollapsibleCard";

/** How many people an account has, in a line of the backlog. */
export function ContactsCell({ row, tour }: { row: BacklogRow; tour?: string }) {
  if (row.contacts_state === "finding" && !row.contacts_ready) return <span className="text-fg-muted">Finding…</span>;
  if (row.contacts_state === "waiting" && !row.contacts_ready && !row.contacts_pending) return <span className="text-fg-subtle">—</span>;
  if (row.contacts_state === "failed" && !row.contacts_ready) return <Badge tone="danger">Failed</Badge>;
  return (
    <span className="flex flex-wrap items-center gap-1 whitespace-nowrap" data-tour={tour}>
      <span className="tabular-nums">{row.contacts_ready} ready</span>
      {row.contacts_pending ? <Tag color="amber">{row.contacts_pending === 1 ? "1 prospect needs your review" : `${row.contacts_pending} prospects need your review`}</Tag> : null}
      {row.contacts_thin ? <Badge tone="warning">Thin</Badge> : null}
    </span>
  );
}

/** Accounts prospecting came up short on. Each stays here until it has 3 ready contacts, with a buyer and a champion. */
export function ThinAccountsCard({ items, onOpen }: { items: ThinAccount[]; onOpen: (id: string) => void }) {
  if (!items.length) return null;
  return (
    <CollapsibleCard title="Thin accounts" icon={<Users aria-hidden className="size-4 text-fg-muted" />} count={items.length} storageKey="backlog-card-thin">
      <ul className="max-h-56 divide-y divide-line-subtle overflow-y-auto">
        {items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
            <div className="min-w-0 flex-1 basis-64">
              <p className="truncate text-sm font-medium text-fg">
                {item.company_name} <span className="font-normal text-fg-muted">{item.domain}</span>
              </p>
              <p className="text-xs break-words text-fg-muted">
                {item.ready} ready{item.pending ? `, ${item.pending} to review` : ""}. Needs {item.missing.join(", ")}.
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => onOpen(item.id)}>
              Review contacts
            </Button>
          </li>
        ))}
      </ul>
    </CollapsibleCard>
  );
}
