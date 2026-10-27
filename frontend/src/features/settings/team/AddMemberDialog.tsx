import { useState } from "react";

import { createUser, type Role } from "@/shared/api/legacyTeam";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { assignable, ROLE_INFO } from "./roles";

interface Props {
  isAdmin: boolean;
  onClose: () => void;
  onAdded: () => void;
}

/** Add someone before their first sign-in, so records and imports can be assigned to them now. */
export function AddMemberDialog({ isAdmin, onClose, onAdded }: Props) {
  const [form, setForm] = useState({ name: "", email: "", role: "sdr" as Role });
  const [saving, setSaving] = useState(false);
  const email = form.email.trim().toLowerCase();
  const valid = form.name.trim() && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email);
  const submit = async () => {
    setSaving(true);
    try {
      await createUser({ name: form.name.trim(), email, role: form.role });
      toast.success(`${form.name.trim()} added`, { description: "They sign in with Google using this email." });
      onAdded();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't add them");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Add a team member"
      description="They sign in with Google using this email; until then you can already assign them records."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!valid || saving} onClick={() => void submit()}>
            {saving ? "Adding…" : "Add member"}
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (valid) void submit();
        }}
      >
        <Field label="Name">
          <Input autoFocus value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
        </Field>
        <Field label="Work email" hint="Their Google sign-in address">
          <Input type="email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} />
        </Field>
        <Field label="Role" hint={ROLE_INFO[form.role].does}>
          <Select value={form.role} onChange={(event) => setForm({ ...form, role: event.target.value as Role })}>
            {assignable(isAdmin).map((role) => (
              <option key={role} value={role}>
                {ROLE_INFO[role].label}
              </option>
            ))}
          </Select>
        </Field>
      </form>
    </Dialog>
  );
}
