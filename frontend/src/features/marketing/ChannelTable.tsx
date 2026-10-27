import { Radio } from "lucide-react";

import type { ChannelRow, FunnelStepKey } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, EmptyState } from "@/shared/ui";
import { percent } from "./format";

const COLUMNS: { key: FunnelStepKey; label: string }[] = [
  { key: "added", label: "MQLs" },
  { key: "assigned", label: "Assigned" },
  { key: "touched", label: "Touched" },
  { key: "demo_scheduled", label: "Demo" },
  { key: "closed_won", label: "Won" },
];

/** Which channels and events bring leads that turn into demos. */
export function ChannelTable({ channels, onOpen }: { channels: ChannelRow[]; onOpen: (row: ChannelRow, step: FunnelStepKey) => void }) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Radio aria-hidden className="size-4 text-fg-muted" /> By channel
          </span>
        }
      />
      {channels.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[30rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-xs text-fg-muted">
                <th className="px-4 py-2 text-left font-medium">Channel</th>
                {COLUMNS.map((column) => (
                  <th key={column.key} className="px-2 py-2 text-right font-medium">
                    {column.label}
                  </th>
                ))}
                <th className="px-4 py-2 text-right font-medium">To demo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {channels.map((row) => (
                <tr key={row.value || "unspecified"}>
                  <td className="max-w-56 truncate px-4 py-2 text-fg" title={row.label}>
                    {row.label}
                  </td>
                  {COLUMNS.map((column) => (
                    <td key={column.key} className="px-2 py-2 text-right tabular-nums">
                      {row[column.key] ? (
                        <button type="button" className="font-medium text-fg hover:text-accent hover:underline" onClick={() => onOpen(row, column.key)}>
                          {formatNumber(row[column.key])}
                        </button>
                      ) : (
                        <span className="text-fg-subtle">0</span>
                      )}
                    </td>
                  ))}
                  <td className="px-4 py-2 text-right font-medium text-fg tabular-nums">{percent(row.to_demo_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState title="No marketing leads in this range" description="Pick a longer range, or add leads from a form, an event or an import." />
      )}
    </Card>
  );
}
