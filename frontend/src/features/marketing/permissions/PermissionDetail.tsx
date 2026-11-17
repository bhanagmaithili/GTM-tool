import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetClientPermissionQueryKey, getListClientPermissionsQueryKey, useApprovePendingChange, useCancelPendingChange, useChangeClientPermission, useGetClientPermission } from "@/shared/api/generated/advocacy/advocacy";
import type { ClientPermissionDetail } from "@/shared/api/generated/model";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, ErrorState, Field, Input, Select, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { kindLabel, RECORDED, STATUS } from "./permissions";

type Recorded = (typeof RECORDED)[number];

const EVENT_WORDS: Record<string, string> = { created: "recorded it", change_requested: "proposed a change", step_approved: "approved a step", change_cancelled: "cancelled the waiting change" };

/** One permission: where it stands, the sign-off, and every change with what it was. Nothing is deleted: withdraw it instead. */
export function PermissionDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const permission = useGetClientPermission(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={permission.data ? `${permission.data.account.name}: ${kindLabel(permission.data.kind)}` : "Permission"}>
      {permission.isLoading ? <Skeleton className="h-64" /> : permission.error || !permission.data ? <ErrorState title="Couldn't open this permission" /> : <Body permission={permission.data} />}
    </Dialog>
  );
}

function Body({ permission }: { permission: ClientPermissionDetail }) {
  const queryClient = useQueryClient();
  const change = useChangeClientPermission();
  const [status, setStatus] = useState<Recorded>(permission.recorded_status);
  const [who, setWho] = useState(permission.granted_by_name ?? "");
  const [proof, setProof] = useState(permission.evidence_url ?? "");
  const [expires, setExpires] = useState(permission.expires_on ?? "");
  const [notes, setNotes] = useState(permission.notes ?? "");
  const shown = STATUS[permission.status] ?? { label: permission.status, color: "gray" as const };
  const { data: me } = useMe();
  const approve = useApprovePendingChange();
  const cancel = useCancelPendingChange();
  const pending = permission.pending;
  // The server decides; this only keeps a button away from someone it would refuse: the proposer cannot approve (an admin may), and only the proposer, the person whose step it is, or an admin can cancel.
  const admin = Boolean(me?.is_admin);
  const canApprove = Boolean(pending) && (admin || (pending?.approver?.id === me?.id && pending?.proposed_by?.id !== me?.id));
  const canCancel = Boolean(pending) && (admin || pending?.approver?.id === me?.id || pending?.proposed_by?.id === me?.id);
  const refresh = () => {
    for (const key of [getGetClientPermissionQueryKey(permission.id), getListClientPermissionsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const decide = async (kind: "approve" | "cancel") => {
    try {
      if (kind === "approve") await approve.mutateAsync({ permissionId: permission.id });
      else await cancel.mutateAsync({ permissionId: permission.id, data: {} });
      toast.success(kind === "approve" ? "Approved" : "Change cancelled");
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't go through");
    }
  };

  const save = async () => {
    try {
      const saved = await change.mutateAsync({ permissionId: permission.id, data: { status, granted_by_name: who.trim() || null, evidence_url: proof.trim() || null, expires_on: expires || null, notes: notes.trim() || null } });
      toast.success(saved.pending && !permission.pending ? "Sent for approval: it stays as it was until then" : "Saved");
      for (const key of [getGetClientPermissionQueryKey(permission.id), getListClientPermissionsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
        <Tag color={shown.color}>{shown.label}</Tag>
        {permission.granted_on ? <span>agreed {formatDate(permission.granted_on)}</span> : null}
        {permission.granted_by_title ? <span>· {permission.granted_by_title}</span> : null}
      </div>
      {pending ? (
        <section aria-label="Change waiting for approval" className="rounded-md border border-border bg-surface-muted p-3 text-sm">
          <p className="font-medium">A change is waiting for approval{pending.step ? ` · ${pending.step}` : ""}</p>
          <p className="mt-1 whitespace-pre-wrap text-fg-muted">{pending.summary}</p>
          <p className="mt-1 text-fg-muted">
            {pending.approver ? `${pending.approver.name} approves this step. ` : ""}Until it is approved the permission stays as it was.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {canApprove ? (
              <Button variant="primary" loading={approve.isPending} onClick={() => void decide("approve")}>
                Approve this step
              </Button>
            ) : null}
            {canCancel ? (
              <Button loading={cancel.isPending} onClick={() => void decide("cancel")}>
                Cancel the change
              </Button>
            ) : null}
          </div>
        </section>
      ) : null}
      {permission.scope ? <p className="whitespace-pre-wrap text-sm">{permission.scope}</p> : null}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Where it stands">
          <Select value={status} onChange={(event) => setStatus(event.target.value as Recorded)}>
            {RECORDED.map((value) => (
              <option key={value} value={value}>
                {STATUS[value].label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Who agreed">
          <Input value={who} onChange={(event) => setWho(event.target.value)} />
        </Field>
        <Field label="Sign-off (link to the file or email)">
          <Input value={proof} onChange={(event) => setProof(event.target.value)} />
        </Field>
        <Field label="Ends on">
          <Input type="date" value={expires} onChange={(event) => setExpires(event.target.value)} />
        </Field>
      </div>
      {permission.evidence_url ? (
        <a className="text-sm font-medium text-fg underline underline-offset-2" href={permission.evidence_url} target="_blank" rel="noreferrer">
          Open the sign-off
        </a>
      ) : null}
      <Field label="Notes">
        <Textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} />
      </Field>
      <div>
        <Button variant="primary" loading={change.isPending} onClick={() => void save()}>
          Save changes
        </Button>
      </div>
      <section aria-label="Change log">
        <h3 className="mb-2 text-sm font-medium">Change log</h3>
        <ol className="flex flex-col gap-2">
          {permission.events
            .slice()
            .reverse()
            .map((event) => (
              <li key={event.id} className="text-sm">
                <span className="font-medium">{event.by?.name ?? "Someone"}</span> {EVENT_WORDS[event.kind] ?? "changed it"}
                <span className="text-fg-muted"> · {formatDateTime(event.created_at)}</span>
                {event.body ? <p className="mt-0.5 whitespace-pre-wrap text-fg-muted">{event.body}</p> : null}
              </li>
            ))}
        </ol>
      </section>
    </div>
  );
}
