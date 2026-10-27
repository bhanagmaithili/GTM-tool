import type { ListProspectsParams, ProspectListItem } from "@/shared/api/generated/model";
import { listProspects } from "@/shared/api/generated/prospects/prospects";
import { fetchAllPages, useRowSelection } from "@/shared/lib/useRowSelection";

/** Every prospect matching the filters, fetched page by page. */
export function fetchMatching(filters: ListProspectsParams): Promise<ProspectListItem[]> {
  return fetchAllPages((limit, offset) => listProspects({ ...filters, limit, offset }));
}

export function useProspectSelection(pageRows: ProspectListItem[] | undefined, total: number, filters: ListProspectsParams) {
  return useRowSelection(pageRows, total, filters, fetchMatching);
}
