import { useEffect } from "react";

/**
 * A paged list whose page now runs past the end (its last rows were deleted, or a saved link points beyond a list
 * that shrank) goes back to its last page, instead of an empty page that reads as "nothing here".
 * Pass `total` only from a fresh answer, not placeholder data from the previous page.
 */
export function usePageInRange(total: number | undefined, page: number, pageSize: number, setPage: (page: number) => void) {
  useEffect(() => {
    if (total === undefined || page === 0) return;
    const last = Math.max(0, Math.ceil(total / pageSize) - 1);
    if (page > last) setPage(last);
  }, [page, pageSize, setPage, total]);
}
