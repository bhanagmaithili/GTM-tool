import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import { useGetContentPieceCounts } from "@/shared/api/generated/content/content";
import type { PieceListRow, PieceStatus } from "../piecepage/piecesListApi";

/** The Review and publish page's five tabs: To review (what waits on ME, the default), Pending approval (in review, with someone else), Ready to publish (approved, with the publish actions: the Publish page's content), Published (posted) and All. `view` is the backend's own name for each (hand D); the page asks the server, it does not guess who a piece waits on. */
export type PieceTab = "review" | "pending" | "ready" | "published" | "all";
export const TABS: { key: PieceTab; label: string }[] = [{ key: "review", label: "To review" }, { key: "pending", label: "Pending approval" }, { key: "ready", label: "Ready to publish" }, { key: "published", label: "Published" }, { key: "all", label: "All" }];
export const tabOf = (value: string | null): PieceTab => (value === "pending" || value === "ready" || value === "published" || value === "all" ? value : "review");

/** Where a row opens: always the piece page. Review, approval and the Publish card (copy, draft, Mark as posted) are all on it; no list tab has a side panel. */
export const rowTarget = (row: Pick<PieceListRow, "piece_id">): string => `/marketing/pieces/${row.piece_id}`;

/** What GET /api/v2/content-pieces?view= returns for one piece (hand D's list: new-flow channels only, the tab's own rule decides who it waits on). Only what the list shows is typed here. */
interface ApiPiece { id: string; title: string; kind: string; channel: string | null; status: PieceStatus; author: { id: string; name: string } | null; owner: { id: string; name: string } | null; waiting_on?: { id: string; name: string } | null; updated_at: string }
const isTest = (title: string) => /\bTEST\b/.test(title);
const toRow = (p: ApiPiece): PieceListRow => ({ piece_id: p.id, title: p.title, is_test: isTest(p.title), kind: p.kind, channel: p.channel, status: p.status, waiting_on: (p.waiting_on ?? p.owner)?.name ?? null, waiting_on_id: (p.waiting_on ?? p.owner)?.id ?? null, author: p.author?.name ?? null, updated_at: p.updated_at });

export const useTabPieces = (tab: PieceTab, status: PieceStatus | "", channel: string) => {
  const params = new URLSearchParams({ view: tab });
  if (tab === "all" && status) params.set("status", status);
  return useQuery({
    queryKey: ["/api/v2/content-pieces", "view", tab, status],
    queryFn: async () => {
      const rows = (await apiFetch<ApiPiece[]>(`/api/v2/content-pieces?${params}`)).map(toRow);
      return { rows, channels: [...new Set(rows.map((r) => r.channel).filter((c): c is string => Boolean(c)))].sort() };
    },
    select: (data) => ({ ...data, rows: channel ? data.rows.filter((r) => r.channel === channel) : data.rows }),
    retry: false, // a 403 means the list is not open to this person: said once
  });
};

/** The number on each tab, from the same queues as its rows (the counts endpoint gains `review`, `pending`, `ready`, `published` and `all_new_flow`; until the client is regenerated they are read through this type). */
export function useTabCounts(): Partial<Record<PieceTab, number>> {
  const counts = useGetContentPieceCounts({ query: { retry: false, staleTime: 15_000 } }).data as (Record<string, number> | undefined);
  return { review: counts?.review, pending: counts?.pending, ready: counts?.ready, published: counts?.published, all: counts?.all_new_flow };
}
