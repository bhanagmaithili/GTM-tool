import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { getWorkflowBrevoSenderQueryKey, useWorkflowBrevoSender, useWorkflowSaveBrevoSender } from "@/shared/api/generated/marketing-workflows/marketing-workflows";
import { ApiError } from "@/shared/api/http";
import { Button, Input, Skeleton, toast } from "@/shared/ui";

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be saved. Try again.");

/** The Newsletter's Brevo sender (name and email): the Brevo packager needs both before a newsletter draft can be made. Marketing admins only (a 403 shows nothing). Saving sends nothing. */
export function BrevoSenderRow() {
  const query = useWorkflowBrevoSender();
  const save = useWorkflowSaveBrevoSender();
  const queryClient = useQueryClient();
  const row = query.data;
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (row) { setName(row.name ?? ""); setEmail(row.email ?? ""); setError(null); } }, [row?.name, row?.email]); // eslint-disable-line react-hooks/exhaustive-deps
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError || !row) return null; // not a marketing admin, or not loaded: no row
  const problem = !name.trim() ? "Type the sender name." : !EMAIL.test(email.trim()) ? "Type the sender email as name@company.com." : null;
  const unchanged = name.trim() === (row.name ?? "") && email.trim() === (row.email ?? "");
  return (
    <section className="flex flex-col gap-2 border-t border-line-subtle pt-3" aria-label="Newsletter sender">
      <h3 className="text-xs font-semibold">Newsletter sender (Brevo)</h3>
      <p className="text-xs text-fg-muted">The name and email the newsletter draft goes out under. The Brevo packager needs both. {row.set ? "Set." : "Not set yet: the newsletter cannot be packaged."} Saving sends nothing.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs">Sender name<Input aria-label="Sender name" className="w-56" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="flex flex-col gap-1 text-xs">Sender email<Input aria-label="Sender email" className="w-64" maxLength={200} value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <Button size="sm" disabled={save.isPending || unchanged || problem !== null} loading={save.isPending}
          onClick={() => save.mutate({ data: { name: name.trim(), email: email.trim() } }, { onSuccess: () => { setError(null); toast.success("Newsletter sender saved. Nothing was sent."); void queryClient.invalidateQueries({ queryKey: getWorkflowBrevoSenderQueryKey() }); }, onError: (e) => setError(why(e)) })}>Save sender</Button>
      </div>
      {!unchanged && problem ? <p role="alert" className="text-xs text-danger">{problem}</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
