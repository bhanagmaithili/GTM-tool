import { Navigate, useSearchParams } from "react-router-dom";

import { useGetContentPiece } from "@/shared/api/generated/content/content";
import { Skeleton } from "@/shared/ui";

/** The old /marketing/review-send address (bells, emails and bookmarks made before the page went away): it is only a redirect, by the ACTION the piece needs. An approved piece is ready to make live: the Ready to publish tab, its drawer open. Anything else (to write, to review, to approve, posted, or a piece that cannot be read) is read and acted on its own page. No piece named: the Review tab of Pieces. */
export function targetFor(id: string | null, status?: string, canReview?: boolean): string {
  if (!id) return "/marketing/pieces?tab=review";
  if (status === "in_review" && canReview === false) return `/marketing/pieces?tab=pending&piece=${id}`; // with another reviewer: its page opens read only, with the reason
  return status === "approved" ? `/marketing/pieces?tab=ready&piece=${id}` : `/marketing/pieces/${id}`;
}

export default function ReviewSendRedirect() {
  const [params] = useSearchParams();
  const id = params.get("piece");
  const piece = useGetContentPiece(id ?? "", { query: { enabled: Boolean(id), retry: false } });
  if (id && piece.isLoading) return <div className="p-4 md:p-6"><Skeleton className="h-24 w-full" /></div>;
  return <Navigate replace to={targetFor(id, piece.data?.status, (piece.data as { can_review?: boolean } | undefined)?.can_review)} />;
}
