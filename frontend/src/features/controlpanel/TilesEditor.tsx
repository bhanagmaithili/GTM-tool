import { useState } from "react";

import { useControlDeleteTile, useControlTiles } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanTileConfig } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, Skeleton, toast } from "@/shared/ui";
import { problem, useRefreshPlan } from "./forms";
import { MetricsImport } from "./MetricsImport";
import { TileForm, ValueForm } from "./TileForms";

type Mode = { kind: "list" } | { kind: "import" } | { kind: "tile"; tile?: PlanTileConfig } | { kind: "value"; tile: PlanTileConfig };

/** Edit a motion's Results tiles: where each number comes from, its target, and typed numbers with their source and as-of date. Marketing admins only. */
export function TilesEditor({ motionKey, onClose }: { motionKey: string; onClose: () => void }) {
  const query = useControlTiles(motionKey);
  const [mode, setMode] = useState<Mode>({ kind: "list" });
  const refresh = useRefreshPlan();
  const remove = useControlDeleteTile();
  const kinds = query.data?.kinds ?? {};
  const back = () => setMode({ kind: "list" });

  if (mode.kind === "tile") return <TileForm motionKey={motionKey} tile={mode.tile} kinds={kinds} readers={query.data?.crm_readers} eventReaders={query.data?.event_readers} events={query.data?.events} sourceReaders={query.data?.source_readers} leadSources={query.data?.lead_sources} onClose={back} />;
  if (mode.kind === "import") return <MetricsImport onClose={back} />;
  if (mode.kind === "value") return <ValueForm tile={mode.tile} onClose={back} />;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Results tiles" description="Each tile reads its number from a source. Typed numbers need a source and the date they are true for." footer={<Button onClick={onClose}>Done</Button>}>
      <div className="flex flex-col gap-3">
        <span className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => setMode({ kind: "tile" })}>Add tile</Button>
          <Button size="sm" variant="secondary" onClick={() => setMode({ kind: "import" })}>Import numbers from a CSV</Button>
        </span>
        {query.isPending ? <Skeleton className="h-20 w-full" /> : null}
        {query.data?.items.length === 0 ? <p className="text-sm text-fg-muted">No tiles yet.</p> : null}
        <ul className="flex flex-col gap-2">
          {query.data?.items.map((t) => (
            <li key={t.id} className="flex flex-col gap-1 rounded-md border border-line-subtle p-3">
              <span className="font-medium">{t.label}</span>
              <span className="text-xs text-fg-muted">{t.help}{t.source_ref ? ` (${t.source_ref})` : ""}</span>
              <span className="text-sm tabular-nums">
                {t.value ?? "No value yet"}{t.target != null ? ` of ${t.target}` : ""}
                {t.value_source ? <span className="text-xs text-fg-muted"> · {t.value_source}{t.value_as_of ? `, as of ${formatDateTime(t.value_as_of)}` : ""}</span> : null}
              </span>
              <span className="flex flex-wrap gap-1">
                <Button size="sm" variant="ghost" onClick={() => setMode({ kind: "tile", tile: t })}>Edit</Button>
                {t.can_enter ? <Button size="sm" variant="ghost" onClick={() => setMode({ kind: "value", tile: t })}>Enter number</Button> : null}
                <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => remove.mutate({ tileId: t.id }, { onSuccess: () => { toast.success("Tile removed"); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't remove it.")) })}>Remove</Button>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </Dialog>
  );
}
