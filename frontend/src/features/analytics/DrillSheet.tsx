import { useQuery } from "@tanstack/react-query";

import type { DealRow } from "./dealRows";
import { DealListSheet, type DealColumn } from "./DealListSheet";

export interface Drill {
  /** Identifies the list for caching, e.g. ["bucket", "next_1w", scope]. */
  key: unknown[];
  title: string;
  subtitle?: string;
  columns: DealColumn[];
  noteLabel?: string;
  /** Rows already in hand… */
  rows?: DealRow[];
  /** …or how to fetch them. */
  load?: () => Promise<DealRow[]>;
}

/** Opens the deals behind any number on the page, fetched only when asked for. */
export function DrillSheet({ drill, onClose }: { drill: Drill; onClose: () => void }) {
  const query = useQuery({ queryKey: ["analytics-drill", ...drill.key], queryFn: () => (drill.load ? drill.load() : Promise.resolve(drill.rows ?? [])), enabled: !drill.rows });
  return (
    <DealListSheet
      title={drill.title}
      subtitle={drill.subtitle}
      rows={drill.rows ?? query.data}
      loading={!drill.rows && query.isLoading}
      error={query.error}
      columns={drill.columns}
      noteLabel={drill.noteLabel}
      onClose={onClose}
    />
  );
}
