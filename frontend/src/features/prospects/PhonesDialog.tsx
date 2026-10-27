import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import type { PhoneNumber } from "@/shared/api/generated/model";
import { Button, Dialog, Input, Select } from "@/shared/ui";

const LABELS = [
  { value: "mobile", label: "Mobile" },
  { value: "direct", label: "Direct" },
  { value: "office", label: "Office" },
  { value: "other", label: "Other" },
];

interface Props {
  phones: PhoneNumber[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSave: (phones: PhoneNumber[]) => Promise<unknown>;
}

/** The prospect's other numbers, each with a label. Blank rows are dropped on save. */
export function PhonesDialog({ phones, open, onOpenChange, onSave }: Props) {
  const [rows, setRows] = useState<PhoneNumber[]>(phones);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) setRows(phones.length ? phones : [{ number: "", label: "mobile" }]);
  }, [open, phones]);

  const change = (index: number, patch: Partial<PhoneNumber>) => setRows((current) => current.map((row, at) => (at === index ? { ...row, ...patch } : row)));

  const save = async () => {
    setSaving(true);
    try {
      await onSave(rows.map((row) => ({ number: row.number.trim(), label: row.label ?? null })).filter((row) => row.number));
      onOpenChange(false);
    } catch {
      // useProspectPatch has said what went wrong; keep the rows to fix them.
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Other phone numbers"
      description="The main number stays on the prospect; these are extra ways to reach them."
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            Save numbers
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-2">
        {rows.map((row, index) => (
          <div key={index} className="flex items-center gap-2">
            <Input aria-label="Phone number" value={row.number} onChange={(event) => change(index, { number: event.target.value })} placeholder="+1 512 555 0134" className="flex-1" />
            <Select aria-label="Label" value={row.label ?? "other"} onChange={(event) => change(index, { label: event.target.value })} className="w-28">
              {LABELS.map((label) => (
                <option key={label.value} value={label.value}>
                  {label.label}
                </option>
              ))}
            </Select>
            <Button size="icon" variant="ghost" aria-label="Remove this number" onClick={() => setRows((current) => current.filter((_, at) => at !== index))}>
              <Trash2 />
            </Button>
          </div>
        ))}
        <Button size="sm" variant="ghost" className="self-start" disabled={rows.length >= 10} onClick={() => setRows((current) => [...current, { number: "", label: "mobile" }])}>
          <Plus /> Add a number
        </Button>
      </div>
    </Dialog>
  );
}
