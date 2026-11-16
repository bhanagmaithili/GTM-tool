import { useState } from "react";

import { useControlChangeGuide } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { GuideBlock } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { problem, useRefreshPlan } from "./forms";

/** Edit one How it feeds block: every row, one box per column. Saving keeps the change without a release. */
export function GuideEditor({ block, onClose }: { block: GuideBlock; onClose: () => void }) {
  const [rows, setRows] = useState<string[][]>(block.rows.map((r) => [...r]));
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const save = useControlChangeGuide({ mutation: { onSuccess: () => { toast.success("Saved"); void refresh(); onClose(); }, onError: (e) => setError(problem(e, "It didn't save. Try again.")) } });
  const set = (r: number, c: number, v: string) => setRows(rows.map((row, i) => (i === r ? row.map((cell, j) => (j === c ? v : cell)) : row)));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit: ${block.title}`} description="Changes show on this tab straight away. Anything marked Needs build is a gap: keep it current as work ships."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={save.isPending} onClick={() => save.mutate({ block: block.key, data: { rows } })}>Save</Button></>}>
      <div className="flex flex-col gap-4">
        {rows.map((row, r) => (
          <fieldset key={r} className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
            <legend className="px-1 text-xs text-fg-muted">Row {r + 1}</legend>
            {block.heads.map((h, c) => <Field key={h} label={h}><Input value={row[c] ?? ""} onChange={(e) => set(r, c, e.target.value)} /></Field>)}
            <Button size="sm" variant="ghost" className="self-start" onClick={() => setRows(rows.filter((_, i) => i !== r))}>Remove row {r + 1}</Button>
          </fieldset>
        ))}
        <Button size="sm" className="self-start" onClick={() => setRows([...rows, block.heads.map(() => "")])}>Add a row</Button>
      </div>
    </Dialog>
  );
}
