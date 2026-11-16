import { useState } from "react";

import { useControlGuide } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { GuideBlock } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { cn } from "@/shared/lib/cn";
import { Button, Card, CardBody, CardHeader, Skeleton } from "@/shared/ui";
import { GuideEditor } from "./GuideEditor";

function Table({ block, live }: { block: GuideBlock; live?: Record<string, string> }) {
  const grid = block.heads.length === 4 ? "md:grid-cols-4" : "md:grid-cols-3";
  return (
    <div className="flex flex-col text-sm">
      {block.rows.map((r) => (
        <div key={r[0]} className={cn("grid gap-x-3 gap-y-0.5 border-b border-line-subtle py-2.5 last:border-0", grid)}>
          {r.map((cell, i) => (
            <div key={block.heads[i]} className="min-w-0 break-words">
              <span className="block text-xs text-fg-muted">{block.heads[i]}</span>
              {i === 0 ? <span className="font-medium">{cell}</span> : cell}
              {i === 0 && live?.[cell.split(" ")[0]] ? <span className="block text-xs text-fg-muted">Now: {live[cell.split(" ")[0]]}</span> : null}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

/** How the plan feeds the CRM. The wording is data an admin edits here, so a gap marked Needs build can be marked built the day it ships; Who owns what carries live counts. */
export function HowItFeedsTab() {
  const query = useControlGuide();
  const [editing, setEditing] = useState<GuideBlock | null>(null);
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError || !query.data) return <p className="text-sm text-fg-muted">Couldn't load this tab.</p>;
  const { blocks, live } = query.data;
  const cycle = blocks.find((b) => b.key === "cycle");
  return (
    <div className="flex flex-col gap-4">
      {blocks.map((b) => (
        <Card key={b.key}>
          <CardHeader title={b.title} actions={<Button size="sm" variant="ghost" onClick={() => setEditing(b)}>Edit {b.title.toLowerCase()}</Button>} />
          <CardBody className={b === cycle ? "grid gap-3 md:grid-cols-5" : undefined}>
            {b === cycle ? b.rows.map(([title, text], i) => (
              <div key={title} className="rounded-md border border-line-subtle p-3"><div className="text-xs text-fg-muted">{i + 1}</div><div className="font-medium">{title}</div><p className="mt-1 text-sm text-fg-muted">{text}</p></div>
            )) : (
              <>
                {b.note ? <p className="text-xs text-fg-muted">{b.note}</p> : null}
                <Table block={b} live={b.key === "owns" ? live : undefined} />
              </>
            )}
            {b.edited && b.updated_at ? <p className="text-xs text-fg-muted md:col-span-5">Last edited by {b.updated_by?.name ?? "an admin"} on {formatDay(b.updated_at)}.</p> : null}
          </CardBody>
        </Card>
      ))}
      {editing ? <GuideEditor block={editing} onClose={() => setEditing(null)} /> : null}
    </div>
  );
}
