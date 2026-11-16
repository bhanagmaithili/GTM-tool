import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetMeasureDaysQueryKey, useGetMeasureDays, usePutMeasureDays } from "@/shared/api/generated/content/content";
import { Button, Field, Input, toast } from "@/shared/ui";

/** Admins: how many days after a piece is posted its Measure task is made, per kind. 0 means no Measure task for that kind. Tasks already made keep their dates. */
export function MeasureDays() {
  const queryClient = useQueryClient();
  const days = useGetMeasureDays();
  const save = usePutMeasureDays();
  const [edits, setEdits] = useState<Record<string, string>>({});
  if (!days.data) return null;
  const changed = days.data.kinds.filter((k) => edits[k.kind] !== undefined && Number(edits[k.kind]) !== k.days);
  const submit = async () => {
    try {
      await save.mutateAsync({ data: { days: Object.fromEntries(changed.map((k) => [k.kind, Math.min(365, Math.max(0, Math.round(Number(edits[k.kind]) || 0)))])) } });
      await queryClient.invalidateQueries({ queryKey: getGetMeasureDaysQueryKey() });
      setEdits({});
      toast.success("Measure days saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
  };
  return (
    <div className="flex flex-col gap-3 border-t border-line-subtle pt-3">
      <div className="min-w-0">
        <p className="text-sm font-medium">Measure task: days after posting</p>
        <p className="text-sm text-fg-muted">A posted piece gets a Measure task this many days after it is posted (while the daily runner is on). 0 means none for that kind. Tasks already made keep their dates. A Measure step on a sequence overrides this.</p>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {days.data.kinds.map((k) => (
          <Field key={k.kind} label={k.label}>
            <Input type="number" min={0} max={365} inputMode="numeric" value={edits[k.kind] ?? String(k.days)} onChange={(event) => setEdits((current) => ({ ...current, [k.kind]: event.target.value }))} />
          </Field>
        ))}
      </div>
      <div>
        <Button size="sm" disabled={save.isPending || changed.length === 0} onClick={() => void submit()}>
          Save days
        </Button>
      </div>
    </div>
  );
}
