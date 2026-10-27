import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useForm } from "react-hook-form";

import {
  getGetAccountHistoryQueryKey,
  getGetAccountQueryKey,
  useUpdateAccount,
} from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions, AccountPatch } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, Textarea, toast } from "@/shared/ui";

const TEXT_FIELDS = [
  "name", "industry", "vertical", "region", "headquarters", "funding_stage", "ownership_stage", "priority_tag",
  "disposition", "recommended_outreach_lane", "description", "account_thesis", "why_now", "beacon_angle",
  "outbound_summary", "rep_feedback", "pe_investors", "vc_investors", "strategic_investors",
] as const; // prettier-ignore
type TextField = (typeof TEXT_FIELDS)[number];
type FormValues = Record<TextField, string> & { employee_count: string };

function toForm(account: AccountDetail): FormValues {
  const values = Object.fromEntries(TEXT_FIELDS.map((field) => [field, account[field] ?? ""])) as Record<TextField, string>;
  return { ...values, employee_count: account.employee_count?.toString() ?? "" };
}

interface Props {
  account: AccountDetail;
  options: AccountOptions | undefined;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function EditAccountDialog({ account, options, open, onOpenChange }: Props) {
  const queryClient = useQueryClient();
  const form = useForm<FormValues>({ defaultValues: toForm(account) });
  const { register, handleSubmit, reset, formState } = form;

  useEffect(() => {
    if (open) reset(toForm(account));
  }, [account, open, reset]);

  const update = useUpdateAccount({
    mutation: {
      onSuccess: (saved) => {
        queryClient.setQueryData(getGetAccountQueryKey(account.id), saved);
        void queryClient.invalidateQueries({ queryKey: getGetAccountHistoryQueryKey(account.id) });
        toast.success("Account saved");
        onOpenChange(false);
      },
      onError: (error) => {
        if (isApiError(error) && error.status === 409) {
          toast.error("Someone else changed this account. Their changes are loaded; make your edit again.");
          void queryClient.invalidateQueries({ queryKey: getGetAccountQueryKey(account.id) });
          onOpenChange(false);
          return;
        }
        toast.error(isApiError(error) ? error.message : "Couldn't save the account");
      },
    },
  });

  const submit = handleSubmit((values) => {
    // Send only what changed, so a save never overwrites someone else's edit to another field.
    const dirty = formState.dirtyFields as Partial<Record<keyof FormValues, boolean>>;
    const changed: Partial<Record<TextField, string | null>> = {};
    for (const field of TEXT_FIELDS) {
      if (dirty[field]) changed[field] = values[field].trim() || null;
    }
    const patch: AccountPatch = { version: account.version, ...changed };
    if (dirty.employee_count) patch.employee_count = values.employee_count ? Number(values.employee_count) : null;
    if (Object.keys(patch).length === 1) return onOpenChange(false);
    update.mutate({ accountId: account.id, data: patch });
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      side="right"
      title="Edit account"
      description="Changes are saved with your name in the account's history. Status and owners are changed from the page."
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" loading={update.isPending} onClick={() => void submit()}>
            Save changes
          </Button>
        </>
      }
    >
      <form className="grid grid-cols-1 gap-3 sm:grid-cols-2" onSubmit={(event) => void submit(event)}>
        <Field label="Name" className="sm:col-span-2" error={formState.errors.name?.message}>
          <Input {...register("name", { validate: (v) => v.trim().length > 0 || "An account needs a name" })} />
        </Field>
        <Field label="Industry"><Input {...register("industry")} /></Field>
        <Field label="Vertical"><Input {...register("vertical")} /></Field>
        <Field label="Employees"><Input type="number" min={0} {...register("employee_count")} /></Field>
        <Field label="Headquarters"><Input {...register("headquarters")} /></Field>
        <Field label="Region"><Input {...register("region")} /></Field>
        <Field label="Funding stage"><Input {...register("funding_stage")} /></Field>
        <Field label="Ownership"><Input {...register("ownership_stage")} /></Field>
        <Field label="Priority tag"><Input {...register("priority_tag")} placeholder="P0, P1, P2" /></Field>
        <Field label="Disposition">
          <Select {...register("disposition")}>
            <option value="">Unreviewed</option>
            {options?.dispositions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </Select>
        </Field>
        <Field label="Outreach lane">
          <Select {...register("recommended_outreach_lane")}>
            <option value="">Auto / unset</option>
            {options?.lanes.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </Select>
        </Field>
        <Field label="Description" className="sm:col-span-2"><Textarea {...register("description")} /></Field>
        <Field label="Account thesis" className="sm:col-span-2"><Textarea {...register("account_thesis")} /></Field>
        <Field label="Why now" className="sm:col-span-2"><Textarea {...register("why_now")} /></Field>
        <Field label="Beacon angle" className="sm:col-span-2"><Textarea {...register("beacon_angle")} /></Field>
        <Field label="Outbound summary" className="sm:col-span-2"><Textarea {...register("outbound_summary")} /></Field>
        <Field label="Rep feedback" className="sm:col-span-2"><Textarea {...register("rep_feedback")} /></Field>
        <Field label="PE investors"><Input {...register("pe_investors")} /></Field>
        <Field label="VC investors"><Input {...register("vc_investors")} /></Field>
        <Field label="Strategic investors" className="sm:col-span-2"><Input {...register("strategic_investors")} /></Field>
      </form>
    </Dialog>
  );
}
