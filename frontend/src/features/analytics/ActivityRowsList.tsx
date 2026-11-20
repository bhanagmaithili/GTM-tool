import { useEffect, useState } from "react";

import type { QuotaActivityLine, QuotaActivityRows } from "@/shared/api/generated/model";
import { formatNumber, formatStoredTime } from "@/shared/lib/format";
import { useDebounced } from "@/shared/lib/useDebounced";
import { cutQuoted, ended } from "./quoted";
import { EmptyState, ErrorState, Pagination, SearchInput, Select, Skeleton, Tag } from "@/shared/ui";

export type ActivityChannel = "" | "email" | "linkedin" | "call" | "other";
export const PAGE = 200;

const CHANNEL_LABEL: Record<string, string> = { email: "Email", call: "Call", linkedin: "LinkedIn", whatsapp: "WhatsApp" };
const CHANNEL_COLOR: Record<string, "blue" | "green" | "gray"> = { email: "blue", call: "green" };

export interface ActivityQuery {
  q: string;
  channel: ActivityChannel;
  offset: number;
}

/** The search, channel and page of an activity list. The search waits for typing to pause; any change goes back to the first page. */
export function useActivityQuery(): { typed: string; setTyped: (value: string) => void; channel: ActivityChannel; setChannel: (value: ActivityChannel) => void; offset: number; setOffset: (value: number) => void; query: ActivityQuery } {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const [channel, setChannel] = useState<ActivityChannel>("");
  const [offset, setOffset] = useState(0);
  useEffect(() => setOffset(0), [q, channel]);
  return { typed, setTyped, channel, setChannel, offset, setOffset, query: { q, channel, offset } };
}

const LONG = 280;

/** What was written: the words themselves (without the older mail quoted under them or the signature), four lines at most; "Show the whole message" is there whenever anything was cut or the text runs long, and brings everything back. */
function TextLine({ item }: { item: QuotaActivityLine }) {
  const [whole, setWhole] = useState(false);
  const { shown, cut } = cutQuoted(item.text ?? "", item.person ?? "");
  // No blank lines between the words and what follows (a short "no thanks" and the next line of the reply read as one block).
  const words = (shown || (item.text ?? "")).replace(/\n\s*\n+/g, "\n");
  const more = cut || words.length > LONG || ended(words) !== words;
  return (
    <div className="text-xs text-fg-muted">
      {item.subject ? <span className="font-medium text-fg-subtle">{item.subject}: </span> : null}
      <span className="whitespace-pre-wrap">{whole ? item.text : ended(words)}</span>
      {more ? (
        <button type="button" aria-expanded={whole} className="mt-1 block underline decoration-line underline-offset-2 hover:decoration-fg" onClick={() => setWhole(!whole)}>
          {whole ? "Show less" : "Show the whole message"}
        </button>
      ) : null}
    </div>
  );
}

type Controls = ReturnType<typeof useActivityQuery>;

/**
 * What an activity figure counts, with a search (a person's name or company), a channel filter and paging: "showing 200 of 800", so a rep
 * can find a touch, or show that one is missing. The figure's own number is ``all_total``; ``total`` is what matches the search.
 */
export function ActivityRowsList({ data, isLoading, isError, controls, channels = ["email", "linkedin", "call", "other"] }: { data: QuotaActivityRows | undefined; isLoading: boolean; isError: boolean; controls: Controls; channels?: ActivityChannel[] }) {
  const filtered = Boolean(controls.query.q || controls.query.channel);
  // The owner line is the same on every row of a person's own list: say it once above the list, and per row only when it differs.
  const owner = data?.items[0]?.account_owner ?? "";
  const why = data?.items[0]?.why ?? "";
  const sameOwner = Boolean(data && data.items.length > 1 && (owner || why) && data.items.every((item) => (item.account_owner ?? "") === owner && (item.why ?? "") === why));
  // Otherwise said when it changes from the row above, not on every row.
  const ownerLine = (item: { account_owner?: string | null; why?: string | null }) => [item.account_owner ? `Account owner: ${item.account_owner}` : "", item.why ? `Counts: ${item.why}` : ""].filter(Boolean).join(" · ");
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <SearchInput value={controls.typed} onChange={controls.setTyped} placeholder="Search a person, company or text" aria-label="Search a person, company or text" className="w-64" />
        {channels.length > 1 ? (
          <Select aria-label="Channel" value={controls.channel} onChange={(e) => controls.setChannel(e.target.value as ActivityChannel)} className="h-8 w-40">
            <option value="">All channels</option>
            {channels.map((channel) => (
              <option key={channel} value={channel}>
                {channel === "other" ? "Other" : CHANNEL_LABEL[channel]}
              </option>
            ))}
          </Select>
        ) : null}
        {data ? <span className="text-xs text-fg-muted tabular-nums">{filtered ? `${formatNumber(data.total)} of ${formatNumber(data.all_total)} match` : `Showing ${formatNumber(data.items.length)} of ${formatNumber(data.all_total)}`}</span> : null}
        {data && data.total > PAGE ? <span className="text-xs text-fg-subtle tabular-nums">{`Page ${Math.floor(controls.offset / PAGE) + 1} of ${Math.ceil(data.total / PAGE)}: the pager below shows the rest`}</span> : null}
      </div>
      {isLoading ? <Skeleton className="h-24 w-full" /> : null}
      {isError ? <ErrorState title="Couldn't load this list" description="Try again in a moment." /> : null}
      {data && data.all_total === 0 ? <EmptyState title="Nothing counted" description="No activity is counted here for this period." /> : null}
      {data && data.all_total > 0 && data.total === 0 ? <EmptyState title="Nothing matches" description="Try another name or channel." /> : null}
      {data && data.total > 0 ? (
        <>
          {sameOwner ? <p className="text-xs text-fg-subtle">All rows: {[owner ? `Account owner: ${owner}` : "", why ? `Counts: ${why}` : ""].filter(Boolean).join(" · ")}</p> : null}
          <ul className="divide-y divide-line">
            {data.items.map((item, i) => (
              <li key={`${item.at}-${controls.offset}-${i}`} className="grid grid-cols-[7.5rem_5.5rem_1fr] items-start gap-x-3 gap-y-0.5 py-2 text-sm">
                <span className="text-xs text-fg-muted tabular-nums">{formatStoredTime(item.at) ?? item.at}</span>
                <Tag color={CHANNEL_COLOR[item.channel] ?? "gray"}>{CHANNEL_LABEL[item.channel] ?? item.channel}</Tag>
                <div className="min-w-0">
                  <div className="truncate text-fg">{[item.person, item.account].filter(Boolean).join(" · ") || "No person or account on file"}</div>
                  {item.text ? <TextLine item={item} /> : item.subject ? <div className="truncate text-xs text-fg-muted">{item.subject}</div> : null}
                  {item.outcome ? <div className="text-xs text-fg-subtle">{item.outcome.replace(/_/g, " ")}</div> : null}
                  {!sameOwner && ownerLine(item) ? <div className="text-xs text-fg-subtle">{i > 0 && ownerLine(data?.items[i - 1] ?? {}) === ownerLine(item) ? "Same owner as above" : ownerLine(item)}</div> : null}
                </div>
              </li>
            ))}
          </ul>
          {data.total > PAGE ? <Pagination total={data.total} limit={PAGE} offset={controls.offset} onOffsetChange={controls.setOffset} /> : null}
        </>
      ) : null}
    </div>
  );
}
