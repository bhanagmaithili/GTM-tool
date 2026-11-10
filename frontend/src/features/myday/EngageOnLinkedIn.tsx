import { useQueryClient } from "@tanstack/react-query";
import { Linkedin } from "lucide-react";
import { useState } from "react";

import { getGetMyEngageItemsQueryKey, markEngageItemDone, useGetMyEngageItems } from "@/shared/api/generated/linkedin-watch/linkedin-watch";
import type { EngageRow } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Card, CardBody, CardHeader, Switch, Tag, toast } from "@/shared/ui";

const COMPETITOR = new Set(["competitor_comment", "competitor_reaction"]);

function webUrl(value: string | null | undefined): string | undefined {
  return value && /^https:\/\/(www\.)?linkedin\.com\//i.test(value) ? value : undefined;
}

function Row({ row, index, ownList, onDone }: { row: EngageRow; index: number; ownList: boolean; onDone: (row: EngageRow) => void }) {
  const competitors = row.engaged_by.filter((who) => COMPETITOR.has(who.kind) && who.comment);
  // Open link goes where the alert points: the post, else the Sales Navigator page we use. Open profile and Open company only ever go to LinkedIn's own pages,
  // so a rep without Sales Navigator can message straight from them; a Sales Navigator address is never shown under those names (5 Nov 2026).
  const post = webUrl(row.post_url);
  const person = row.person_name ? webUrl(row.profile_url) : undefined;
  const company = row.person_name ? undefined : webUrl(row.company_page_url);
  const link = post ?? webUrl(row.person_url);
  const writing = row.kind === "post" && Boolean(post);
  const others = [person, company].filter(Boolean);
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3" data-tour={`engage-row-${index}`}>
      <div className="flex flex-wrap items-center gap-1.5">
        {row.deal_risk ? <Tag color="red">Deal risk</Tag> : null}
        {row.high_intent ? <Tag color="amber">High intent</Tag> : <Tag>Warm-up</Tag>}
        <span className="min-w-0 truncate text-sm font-medium text-fg">{[row.person_name ?? row.post_author, row.account?.name].filter(Boolean).join(" · ")}</span>
      </div>
      {row.why ? <p className="text-sm break-words text-fg">{row.why}</p> : null}
      {competitors.map((who, at) => (
        <p key={at} className="text-xs break-words text-fg-muted">
          <span className="font-medium text-fg">{who.name}</span>
          {who.company ? ` (${who.company})` : ""}: “{who.comment}”
        </p>
      ))}
      {row.post_text ? <p className="line-clamp-2 text-xs break-words text-fg-muted">{row.post_text}</p> : null}
      {row.engage_angle ? <p className="text-xs break-words text-fg-muted">Angle: {row.engage_angle}</p> : null}
      {/* Only for a post by a competitor on the watch list; a Sales Navigator item about the person's own post or new role isn't one (5 Nov 2026). */}
      {row.competitor_post ? (
        <p className="text-xs text-fg-muted">The post is a competitor's, so don't engage on it: like or comment on one of this person's own recent posts.</p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2 pt-0.5">
        {ownList && post ? (
          <Button asChild size="sm" variant="secondary">
            <a href={post} target="_blank" rel="noreferrer noopener">
              Open post
            </a>
          </Button>
        ) : (
          <>
            {link && !writing && !others.includes(link) ? (
              <Button asChild size="sm" variant="secondary">
                <a href={link} target="_blank" rel="noreferrer noopener">
                  Open link
                </a>
              </Button>
            ) : null}
            {person ? (
              <Button asChild size="sm" variant="secondary">
                <a href={person} target="_blank" rel="noreferrer noopener">
                  Open profile
                </a>
              </Button>
            ) : null}
            {person && row.profile_found ? (
              <span className="text-xs text-fg-muted" title="Found by searching their name and company. Check it's the right person before you message them.">
                found by search
              </span>
            ) : null}
            {company ? (
              <Button asChild size="sm" variant="secondary">
                <a href={company} target="_blank" rel="noreferrer noopener">
                  Open company
                </a>
              </Button>
            ) : null}
          </>
        )}
        {writing ? (
          <Button asChild size="sm" variant="primary">
            <a href={post} target="_blank" rel="noreferrer noopener">
              Write comment
            </a>
          </Button>
        ) : null}
        <Button size="sm" variant="ghost" onClick={() => onDone(row)}>
          Done
        </Button>
      </div>
    </li>
  );
}

function List({ title, rows, tour, ownList = false, onDone }: { title: string; rows: EngageRow[]; tour: string; ownList?: boolean; onDone: (row: EngageRow) => void }) {
  if (!rows.length) return null;
  return (
    <Card data-tour={tour}>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Linkedin aria-hidden className="size-4 text-fg-muted" />
            {title} <span className="font-normal text-fg-muted tabular-nums">{rows.length}</span>
          </span>
        }
      />
      <CardBody className="p-0">
        <ul className="divide-y divide-line-subtle">
          {rows.map((row, index) => (
            <Row key={row.id} row={row} index={index} ownList={ownList} onDone={onDone} />
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

/**
 * My day's Engage on LinkedIn (spec 47.3 and 47.6): posts to engage on at your accounts, deal risk first, then high intent, then warm-ups,
 * with the competitor's comment for context. One engagement Watchtower confirms, or Done, closes it for everyone it was for.
 */
export function EngageOnLinkedIn() {
  const queryClient = useQueryClient();
  const [showTest, setShowTest] = useState(false);
  const query = useGetMyEngageItems(showTest ? { show_test: true } : undefined, { query: { refetchInterval: 5 * 60_000 } });
  const done = async (row: EngageRow) => {
    try {
      await markEngageItemDone(row.id);
      await queryClient.invalidateQueries({ queryKey: getGetMyEngageItemsQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't mark that done");
    }
  };
  const data = query.data;
  if (!data) return null;
  return (
    <>
      {(data.test_items ?? 0) > 0 || showTest ? (
        <label className="flex items-center justify-end gap-2 text-xs text-fg-muted">
          Show test items{data.test_items ? ` (${data.test_items})` : ""}
          <Switch checked={showTest} label="Show test items" onChange={setShowTest} />
        </label>
      ) : null}
      <List title="Engage on LinkedIn" rows={data.engage} tour="engage-on-linkedin" onDone={(row) => void done(row)} />
      <List title="Thought leadership (30 min)" rows={data.thought_leadership} tour="thought-leadership" ownList onDone={(row) => void done(row)} />
    </>
  );
}
