import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { referenceMarketing, type PoolEntry } from "@/features/advocacy/referenceApi";
import { formatDate } from "@/shared/lib/format";
import { Badge, Button, EmptyState, Input, toast } from "@/shared/ui";
import { parseTags, tagsText } from "./labels";

function Row({ entry }: { entry: PoolEntry }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [industry, setIndustry] = useState(entry.industry ?? "");
  const [region, setRegion] = useState(entry.region ?? "");
  const [tags, setTags] = useState(tagsText(entry.use_cases));
  const save = useMutation({
    mutationFn: () => referenceMarketing.changeEntry(entry.id, { industry: industry.trim() || null, region: region.trim() || null, use_cases: parseTags(tags) }),
    onSuccess: () => {
      setEditing(false);
      void queryClient.invalidateQueries({ queryKey: ["reference-pool"] });
    },
    onError: () => toast.error("The tags weren't saved. Try again."),
  });
  return (
    <tr className="border-t border-line-subtle align-top">
      <td className="py-2 pr-3 text-sm font-medium">{entry.account.name}</td>
      <td className="py-2 pr-3 text-sm">
        {editing ? (
          <div className="flex flex-col gap-1">
            <Input aria-label="Industry" value={industry} onChange={(event) => setIndustry(event.target.value)} placeholder="Industry" />
            <Input aria-label="Region" value={region} onChange={(event) => setRegion(event.target.value)} placeholder="Region" />
            <Input aria-label="Use cases" value={tags} onChange={(event) => setTags(event.target.value)} placeholder="Use cases, separated by commas" />
          </div>
        ) : (
          <span className="text-fg-muted">{[entry.industry, entry.region, ...entry.use_cases].filter(Boolean).join(" · ") || "No tags yet"}</span>
        )}
      </td>
      <td className="py-2 pr-3 text-sm tabular-nums">{entry.times_used}</td>
      <td className="py-2 pr-3 text-sm tabular-nums">{entry.calls_given}</td>
      <td className="py-2 pr-3 text-sm">{entry.last_used_on ? formatDate(entry.last_used_on) : "Never"}</td>
      <td className="py-2 pr-3 text-sm">{entry.usable ? <Badge>Can be offered</Badge> : <span className="text-fg-muted">{entry.why_not ?? "Not usable today"}</span>}</td>
      <td className="py-2 text-right">
        {editing ? (
          <Button size="sm" disabled={save.isPending} onClick={() => save.mutate()}>
            Save tags
          </Button>
        ) : (
          <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
            Edit tags
          </Button>
        )}
      </td>
    </tr>
  );
}

/** The customers who may be named as references: their tags, how often they were used, calls given, and whether a granted reference permission lets them be offered today. */
export function PoolTable({ entries }: { entries: PoolEntry[] }) {
  if (!entries.length) return <EmptyState title="Nobody in the pool yet" description="Add a customer below. They are offered for a request only while a granted reference permission is on record." />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left">
        <thead>
          <tr className="text-xs text-fg-muted">
            <th className="pb-1 pr-3 font-medium">Customer</th>
            <th className="pb-1 pr-3 font-medium">Tags</th>
            <th className="pb-1 pr-3 font-medium">Used</th>
            <th className="pb-1 pr-3 font-medium">Calls given</th>
            <th className="pb-1 pr-3 font-medium">Last used</th>
            <th className="pb-1 pr-3 font-medium">Permission</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <Row key={entry.id} entry={entry} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
