import { formatDate, formatRelative } from "@/shared/lib/format";

/**
 * When the current AE or SDR was assigned: the date, and how long ago. An owned row with no date was assigned before it was recorded, and says so;
 * nobody's row has nothing to show.
 */
export function AssignedCell({ at, owned }: { at: string | null | undefined; owned: boolean }) {
  if (at) {
    return (
      <span className="flex flex-col whitespace-nowrap" title={formatRelative(at)}>
        <span className="text-fg">{formatDate(at)}</span>
        <span className="text-xs text-fg-muted">{formatRelative(at)}</span>
      </span>
    );
  }
  return <span className="whitespace-nowrap text-fg-subtle">{owned ? "Before tracking" : "—"}</span>;
}
