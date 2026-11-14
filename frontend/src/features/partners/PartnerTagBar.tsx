import { TagPicker } from "@/features/tags/TagPicker";
import { formatNumber } from "@/shared/lib/format";

/** Put one of your Partnerships tags on (or take it off) the partner accounts ticked in the list. Its own bar so the owner and status bar stays as it is. */
export function PartnerTagBar({ ids }: { ids: string[] }) {
  if (!ids.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface-raised px-4 py-2" data-tour="partner-tag-bar">
      <span className="text-sm text-fg-muted">{formatNumber(ids.length)} ticked</span>
      <TagPicker bulk targets={{ account_ids: ids.slice(0, 5000) }} />
    </div>
  );
}
