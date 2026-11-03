import { useState } from "react";

import type { WatchProfileIn, WatchProfileView } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Switch, Textarea } from "@/shared/ui";

interface Props {
  /** Editing this one, or adding when none. */
  profile: WatchProfileView | null;
  canActivate: boolean;
  onClose: () => void;
  onSave: (body: WatchProfileIn) => Promise<void>;
}

/** Add or edit one profile on the LinkedIn watch list (spec 47.8). */
export function WatchProfileDialog({ profile, canActivate, onClose, onSave }: Props) {
  const [form, setForm] = useState<WatchProfileIn>({
    name: profile?.name ?? "",
    profile_url: profile?.profile_url ?? "",
    type: profile?.type ?? "competitor",
    company: profile?.company ?? "",
    notes: profile?.notes ?? "",
    active: profile ? profile.active : canActivate,
  });
  const [saving, setSaving] = useState(false);
  const set = (change: Partial<WatchProfileIn>) => setForm((before) => ({ ...before, ...change }));
  const save = async () => {
    setSaving(true);
    try {
      await onSave({ ...form, company: form.company?.trim() || null, notes: form.notes?.trim() || null });
      onClose();
    } catch {
      // The caller says what went wrong.
    } finally {
      setSaving(false);
    }
  };
  const blocked = form.active && !canActivate && !profile?.active;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={profile ? `Edit ${profile.name}` : "Add a profile to watch"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={saving} disabled={!form.name.trim() || !form.profile_url.trim() || blocked} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Name">
          <Input value={form.name} onChange={(event) => set({ name: event.target.value })} placeholder="Srikrishnan Ganesan (Co-founder & CEO)" />
        </Field>
        <Field label="LinkedIn address">
          <Input value={form.profile_url} onChange={(event) => set({ profile_url: event.target.value })} placeholder="https://www.linkedin.com/in/their-name/" />
        </Field>
        <Field label="Type">
          <Select value={form.type} onChange={(event) => set({ type: event.target.value as WatchProfileIn["type"] })}>
            <option value="competitor">Competitor: their comments can make deal risk</option>
            <option value="influencer">Influencer: never deal risk</option>
          </Select>
        </Field>
        <Field label="Company">
          <Input value={form.company ?? ""} onChange={(event) => set({ company: event.target.value })} placeholder="Rocketlane" />
        </Field>
        <Field label="Notes">
          <Textarea rows={2} value={form.notes ?? ""} onChange={(event) => set({ notes: event.target.value })} placeholder="Why we watch them" />
        </Field>
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm text-fg">Active</span>
          <Switch checked={form.active ?? false} label="Active" onChange={(active) => set({ active })} />
        </div>
        {blocked ? <p className="text-xs text-warning">10 profiles are active already. Pause one first, or add this one paused.</p> : null}
      </div>
    </Dialog>
  );
}
