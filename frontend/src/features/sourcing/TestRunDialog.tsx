import { useEffect, useState } from "react";

import { startSourcingRun } from "@/shared/api/generated/sourcing/sourcing";
import type { RunStartMotion } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";

interface Props {
  motion: RunStartMotion | null;
  label: string;
  defaults: Record<string, number>;
  onClose: () => void;
  onStarted: () => void;
}

const FIELDS = [
  { key: "target_qualified", label: "Accounts to find", max: 500 },
  { key: "max_researched", label: "Most to research", max: 2000 },
  { key: "max_rounds", label: "Most rounds", max: 50 },
] as const;

/** A small run to check a motion's setup. Its results stay out of the queue until asked for, and start nothing else. */
export function TestRunDialog({ motion, label, defaults, onClose, onStarted }: Props) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (motion) setValues(Object.fromEntries(FIELDS.map((field) => [field.key, String(defaults[field.key] ?? "")])));
    // Only when the dialog opens: the defaults don't change while it's up.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [motion]);
  const invalid = FIELDS.some((field) => {
    const value = Number(values[field.key]);
    return !Number.isInteger(value) || value < 1 || value > field.max;
  });
  const start = async () => {
    if (!motion) return;
    setSaving(true);
    try {
      await startSourcingRun({
        motion, mock_run: true, target_qualified: Number(values.target_qualified), max_researched: Number(values.max_researched), max_rounds: Number(values.max_rounds),
      });
      toast.success("Test run queued. It starts within a minute.");
      onStarted();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the test run");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open={motion !== null}
      onOpenChange={(open) => !open && onClose()}
      title={`Test run: ${label}`}
      description="Results get a Test badge and stay hidden unless you show test runs. They aren't added to the skip list and start no review, intent or notification work."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={start} disabled={saving || invalid}>
            {saving ? "Starting…" : "Start test run"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-3">
        {FIELDS.map((field) => (
          <Field key={field.key} label={field.label}>
            <Input type="number" min={1} max={field.max} value={values[field.key] ?? ""} onChange={(event) => setValues((current) => ({ ...current, [field.key]: event.target.value }))} />
          </Field>
        ))}
      </div>
    </Dialog>
  );
}
