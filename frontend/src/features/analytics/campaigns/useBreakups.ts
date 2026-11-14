import { keepPreviousData } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { useGetAnalyticsCampaignBreakup } from "@/shared/api/generated/analytics/analytics";
import type { ChannelLine } from "@/shared/api/generated/model";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";

/** The server answers for at most this many open rows in one request. */
export const MOST_OPEN = 60;
const CHANNEL = "|ch:";

/** A row's id, as the server takes it: the campaign (or "all") and the row's key. */
export const parentOf = (campaign: string, rowKey: string) =>
  `${campaign}~${rowKey}`;

/** An open channel line's id: its row's id with the channel added, which is the campaign and the line's own key. */
export const channelNode = (parent: string, line: ChannelLine) =>
  `${parent.slice(0, parent.indexOf("~"))}~${line.key}`;

/** The open rows as the URL keeps them: ids joined by commas, with a comma inside an id escaped so the id stays whole. */
export function readOpen(params: URLSearchParams): string[] {
  return (params.get("open") ?? "")
    .split(",")
    .filter(Boolean)
    .map((id) => id.replace(/%2C/g, ",").replace(/%25/g, "%"));
}

const write = (params: URLSearchParams, ids: string[]) => {
  const next = new URLSearchParams(params);
  const escaped = ids.map((id) => id.replace(/%/g, "%25").replace(/,/g, "%2C"));
  if (ids.length) next.set("open", escaped.join(","));
  else next.delete("open");
  return next;
};

export interface Breakups {
  isOpen: (id: string) => boolean;
  toggle: (id: string) => void;
  /** Opens these rows by channel. */
  expandAll: (parents: string[]) => void;
  /** Closes these rows and every channel open under them. */
  collapseAll: (parents: string[]) => void;
  /** A row's channel lines, or nothing while they load. */
  linesFor: (parent: string) => ChannelLine[] | undefined;
  loading: boolean;
  /** False for someone who only sees their own campaigns: channels, no reps. */
  repLevel: boolean;
}

/**
 * Which funnel rows are open, kept in the URL so a link shows the same thing, and their lines by channel and rep.
 * One request covers every open row on screen, and nothing is asked while all are closed.
 */
export function useBreakups(
  scope: AnalyticsScope,
  campaign: string | null,
): Breakups {
  const [params, setParams] = useSearchParams();
  const raw = params.get("open") ?? "";
  const open = useMemo(
    () => new Set(readOpen(new URLSearchParams({ open: raw }))),
    [raw],
  );
  // Only the rows of the table on screen: a campaign's own rows inside it, each campaign's whole row on the list.
  const parents = [...open]
    .filter((id) => !id.includes(CHANNEL))
    .filter((id) =>
      campaign ? id.startsWith(`${campaign}~`) : id.endsWith("~all"),
    )
    .sort()
    .slice(0, MOST_OPEN);
  const query = useGetAnalyticsCampaignBreakup(
    { ...v2Params(scope), parent: parents },
    { query: { enabled: parents.length > 0, placeholderData: keepPreviousData } },
  );
  const change = useCallback(
    (edit: (ids: string[]) => string[]) =>
      setParams((current) => write(current, edit(readOpen(current))), {
        replace: true,
      }),
    [setParams],
  );
  const under = (parents: string[]) => (id: string) =>
    parents.some((parent) => id === parent || id.startsWith(parent + CHANNEL));
  return {
    isOpen: (id) => open.has(id),
    toggle: (id) =>
      change((ids) =>
        ids.includes(id) ? ids.filter((other) => !under([id])(other)) : [...ids, id],
      ),
    expandAll: (all) =>
      change((ids) => [...new Set([...ids, ...all.slice(0, MOST_OPEN)])]),
    collapseAll: (all) => change((ids) => ids.filter((id) => !under(all)(id))),
    linesFor: (parent) =>
      parents.length
        ? query.data?.breakups.find((breakup) => breakup.parent === parent)
            ?.channels
        : undefined,
    loading: query.isFetching,
    repLevel: query.data?.rep_level ?? true,
  };
}
