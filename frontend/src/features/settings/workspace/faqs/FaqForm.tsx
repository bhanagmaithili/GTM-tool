import { useState } from "react";

import type { FaqIn } from "@/shared/api/generated/model";
import { Button, Field, Input, Select, Textarea } from "@/shared/ui";

export const WHERE_LABELS = { sales: "Sales", partner: "Partnerships", both: "Both" } as const;

/** One FAQ's wording and tags. ``risky`` (a price, legal term, security claim or promise in the answer) asks for a tick before it can be saved. */
export function FaqForm({ initial, risky, saving, saveLabel, onSave, onCancel }: { initial: FaqIn; risky?: string[]; saving: boolean; saveLabel: string; onSave: (value: FaqIn) => void; onCancel: () => void }) {
  const [value, setValue] = useState<FaqIn>(initial);
  const set = (patch: Partial<FaqIn>) => setValue((current) => ({ ...current, ...patch }));
  const asks = Boolean(risky?.length);
  return (
    <div className="flex flex-col gap-3 px-4 py-3">
      <Field label="Question">
        <Input aria-label="Question" value={value.question} maxLength={300} onChange={(event) => set({ question: event.target.value })} />
      </Field>
      <Field label="Answer">
        <Textarea aria-label="Answer" rows={4} value={value.answer} maxLength={1200} onChange={(event) => set({ answer: event.target.value })} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-4">
        <Field label="Product area">
          <Input aria-label="Product area" value={value.product_area ?? ""} maxLength={60} onChange={(event) => set({ product_area: event.target.value })} />
        </Field>
        <Field label="Motion">
          <Input aria-label="Motion" value={value.motion ?? ""} maxLength={60} onChange={(event) => set({ motion: event.target.value })} />
        </Field>
        <Field label="Persona">
          <Input aria-label="Persona" value={value.persona ?? ""} maxLength={60} onChange={(event) => set({ persona: event.target.value })} />
        </Field>
        <Field label="Used by">
          <Select aria-label="Used by" value={value.workspace ?? "sales"} onChange={(event) => set({ workspace: event.target.value as FaqIn["workspace"] })}>
            {Object.entries(WHERE_LABELS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {asks ? (
        <label className="flex items-start gap-2 text-sm text-warning">
          <input type="checkbox" checked={Boolean(value.reviewed)} onChange={(event) => set({ reviewed: event.target.checked })} />
          <span>This answer mentions {risky?.join(", ")}. I&apos;ve checked this answer.</span>
        </label>
      ) : null}
      <div className="flex gap-2">
        <Button size="sm" variant="primary" disabled={saving || !value.question.trim() || !value.answer.trim() || (asks && !value.reviewed)} onClick={() => onSave(value)}>
          {saving ? "Saving…" : saveLabel}
        </Button>
        <Button size="sm" variant="ghost" disabled={saving} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
