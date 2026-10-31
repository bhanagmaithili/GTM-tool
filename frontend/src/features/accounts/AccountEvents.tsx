import { CalendarDays } from "lucide-react";

import { useListAccountEvents } from "@/shared/api/generated/events/events";
import type { AccountEvent } from "@/shared/api/generated/model";
import { Card, CardBody, CardHeader, Tag } from "@/shared/ui";
import { ROLE_LABELS } from "@/features/settings/workspace/events/labels";

function Line({ item }: { item: AccountEvent }) {
  return (
    <li className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
      <span className="font-medium text-fg">
        {item.event} {item.edition_year}
      </span>
      <Tag>{ROLE_LABELS[item.role] ?? item.role}</Tag>
      {item.beacon_attending ? <Tag color="green">We're going</Tag> : null}
      {item.confirmed ? null : <Tag color="amber">Not confirmed</Tag>}
      {item.event_date ? <span className="text-xs text-fg-muted">{item.event_date}</span> : null}
      {item.location ? <span className="text-xs text-fg-muted">{item.location}</span> : null}
      {item.source_url && /^https?:\/\//i.test(item.source_url) ? (
        <a href={item.source_url} target="_blank" rel="noreferrer noopener" className="text-xs text-accent hover:underline">
          Source
        </a>
      ) : null}
    </li>
  );
}

/** Where this company shows up: what's coming, then what's past. Nothing to say, no panel. */
export function AccountEvents({ accountId }: { accountId: string }) {
  const { data } = useListAccountEvents(accountId);
  if (!data?.length) return null;
  const upcoming = data.filter((item) => item.upcoming);
  const past = data.filter((item) => !item.upcoming);
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <CalendarDays aria-hidden className="size-4 text-fg-muted" /> Events
          </span>
        }
      />
      <CardBody className="flex flex-col gap-3">
        {upcoming.length ? (
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-fg-muted">Coming up</h3>
            <ul className="flex flex-col gap-1.5">
              {upcoming.map((item) => (
                <Line key={item.id} item={item} />
              ))}
            </ul>
          </section>
        ) : null}
        {past.length ? (
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-fg-muted">Past</h3>
            <ul className="flex flex-col gap-1.5">
              {past.map((item) => (
                <Line key={item.id} item={item} />
              ))}
            </ul>
          </section>
        ) : null}
      </CardBody>
    </Card>
  );
}
