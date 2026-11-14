import type { FunnelRow } from "@/shared/api/generated/model";
import { NumberTable, type Column } from "../journey/NumberTable";

export function FunnelTable({
  rows,
  first,
  columns,
  empty,
}: {
  rows: FunnelRow[];
  first: string;
  columns: Column<FunnelRow>[];
  empty: string;
}) {
  return (
    <NumberTable
      rows={rows}
      columns={columns}
      rowKey={(r) => r.key}
      first={{
        label: first,
        value: (r) => (r.detail ? `${r.label} · ${r.detail}` : r.label),
      }}
      emptyText={empty}
    />
  );
}
