import { useState } from "react";
import { Link } from "react-router-dom";

import { useCan } from "@/shared/session/me";

import { eventLogisticsAddPromotion, eventLogisticsOpenPromotionPiece, eventLogisticsChangePromotion, eventLogisticsRemovePromotion } from "@/shared/api/generated/event-logistics/event-logistics";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, EmptyState, Input, Select, Skeleton, Tag } from "@/shared/ui";
import { Panel, StatusOptions } from "./Section";
import { humanise, useLogistics } from "./shared";

const TYPES = { post: "Post", ad: "LinkedIn ad", email: "Email", landing: "Landing page", tag: "Website tag", signature: "Email signature" } as const;
const PIECE_STATUS: Record<string, string> = { draft: "Draft", in_review: "In review", sent_back: "Sent back", approved: "Approved", posted: "Posted" };
const STATUS = { planned: "Planned", in_progress: "In progress", done: "Done" } as const;

/** The posts, ads, emails, landing page, tag and signatures that tell people about the booth. */
export function PromotionList({ eventId }: { eventId: string }) {
  const { data, query, busy, change } = useLogistics(eventId);
  const team = useListTeamMembers({ query: { enabled: Boolean(data?.can_edit) } }).data ?? [];
  const [type, setType] = useState<keyof typeof TYPES>("post");
  const [title, setTitle] = useState("");
  const [owner, setOwner] = useState("");
  const mayOpen = useCan("marketing_workspace");
  if (query.isLoading) return <Skeleton className="h-32" />;
  if (!data) return null;
  return (
    <Panel title="Promotion" tour="event-promotion" summary={`${data.summary.promotion_done} of ${data.summary.promotion_total} done`}>
        {data.promotions.length ? (
          <ul className="divide-y divide-line-subtle text-sm">
            {data.promotions.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2 py-1.5">
                <Tag>{TYPES[p.type as keyof typeof TYPES] ?? humanise(p.type)}</Tag>
                <span className="min-w-40 flex-1">{p.title || "Untitled"}</span>
                <span className="text-xs text-fg-muted">{[p.owner?.name, p.due_at ? `due ${p.due_at.slice(0, 10)}` : null].filter(Boolean).join(" · ")}</span>
                {p.link && /^https?:\/\//i.test(p.link) ? <a href={p.link} target="_blank" rel="noreferrer noopener" className="text-xs text-accent hover:underline">Link</a> : null}
                {p.piece ? (
                  <Link to="/marketing/review-send" className="text-xs text-accent hover:underline" data-testid="promotion-piece">Review and send: {PIECE_STATUS[p.piece.status] ?? humanise(p.piece.status)}</Link>
                ) : data.can_edit && mayOpen ? (
                  <Button size="xs" variant="secondary" disabled={busy} onClick={() => void change(async () => { await eventLogisticsOpenPromotionPiece(eventId, p.id); })}>Open in Review and send</Button>
                ) : null}
                {p.piece?.posted_url && /^https?:\/\//i.test(p.piece.posted_url) ? <a href={p.piece.posted_url} target="_blank" rel="noreferrer noopener" className="text-xs text-accent hover:underline">Posted</a> : null}
                {data.can_edit ? (
                  <>
                    <Select aria-label={`${p.title ?? p.type} status`} className="w-auto min-w-36" value={p.status} disabled={busy} onChange={(e) => void change(() => eventLogisticsChangePromotion(eventId, p.id, { status: e.target.value as never }))}>
                      <StatusOptions value={p.status} map={STATUS} />
                    </Select>
                    <Button size="xs" variant="ghost" disabled={busy} onClick={() => void change(async () => { await eventLogisticsRemovePromotion(eventId, p.id); })}>Remove</Button>
                  </>
                ) : <Tag color={p.status === "done" ? "green" : "gray"}>{STATUS[p.status as keyof typeof STATUS] ?? humanise(p.status)}</Tag>}
              </li>
            ))}
          </ul>
        ) : <EmptyState title="No promotion planned yet" />}
        {data.can_edit ? (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); void change(() => eventLogisticsAddPromotion(eventId, { type, title: title.trim() || null, owner_id: owner || null })).then(() => setTitle("")); }}>
            <Select aria-label="Kind of promotion" className="w-auto min-w-44" value={type} onChange={(e) => setType(e.target.value as keyof typeof TYPES)}>
              {Object.entries(TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <Input aria-label="Promotion title" placeholder="What it is" className="w-56" value={title} onChange={(e) => setTitle(e.target.value)} />
            <Select aria-label="Promotion owner" className="w-auto min-w-44" value={owner} onChange={(e) => setOwner(e.target.value)}>
              <option value="">No owner yet</option>
              {team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </Select>
            <Button type="submit" size="sm" disabled={busy}>Add</Button>
          </form>
        ) : null}
    </Panel>
  );
}
