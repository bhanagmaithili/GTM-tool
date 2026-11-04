import { useQueryClient } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useState } from "react";

import { getGetAccountIcpQueryKey, setAccountIcp, undoAccountNotAFit, useGetAccountIcp } from "@/shared/api/generated/accounts/accounts";
import type { IcpVerdictIn } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { canMarkNotAFit } from "./NotAFitDialog";

type Verdict = IcpVerdictIn["verdict"];
const VERDICTS: Verdict[] = ["Target", "Needs review", "Non-target"];

/** Spec 51: an account that still needs its ICP verdict, its verdict once it has one, and Not a fit with an admin's undo. Nothing shows for an account with nothing to say. */
export function AccountFit({ accountId }: { accountId: string }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const icp = useGetAccountIcp(accountId);
  const [setting, setSetting] = useState(false);
  const [verdict, setVerdict] = useState<Verdict>("Target");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const state = icp.data;
  if (!state || (!state.gated && !state.verdict && !state.not_a_fit)) return null;
  const judge = canMarkNotAFit(me);
  const refresh = () =>
    void queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/accounts") || String(query.queryKey[0]).startsWith("/api/v2/prospects"),
    });
  const act = async (work: () => Promise<string>) => {
    setBusy(true);
    try {
      toast.success(await work());
      setSetting(false);
      void queryClient.invalidateQueries({
        queryKey: getGetAccountIcpQueryKey(accountId),
      });
      refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div role="status" className="mt-3 flex flex-wrap items-center gap-2 rounded-md bg-tag-amber-bg px-3 py-2 text-xs text-tag-amber-fg" data-tour="account-fit">
      <ShieldAlert aria-hidden className="size-4 shrink-0" />
      <span className="min-w-0 flex-1 basis-64 break-words">
        {state.not_a_fit
          ? `Not a fit: ${state.not_a_fit_reason}. Its prospects were rejected with this reason.`
          : state.gated
            ? state.check === "checking"
              ? "The ICP qualifier is checking this account. Until it has a verdict it isn't prospected, and its people stay out of every queue."
              : "This account needs an ICP verdict before it's prospected. Until then its people stay out of every queue."
            : `ICP verdict: ${state.verdict}${state.tier ? `, tier ${state.tier}` : ""}${state.reason ? `. ${state.reason}` : ""}`}
      </span>
      {state.gated && judge ? (
        <Button size="sm" onClick={() => setSetting(true)}>
          Set verdict
        </Button>
      ) : null}
      {state.not_a_fit && me?.is_admin && !me.impersonated_by ? (
        <Button size="sm" loading={busy} onClick={() => void act(async () => `Not a fit undone. ${(await undoAccountNotAFit(accountId)).prospects_restored} prospects came back.`)}>
          Undo Not a fit
        </Button>
      ) : null}
      <Dialog
        open={setting}
        onOpenChange={(open) => !open && !busy && setSetting(false)}
        title="Set the ICP verdict"
        description="Non-target makes the account Not a fit and rejects its prospects with the reason. An admin can undo it."
        footer={
          <>
            <Button onClick={() => setSetting(false)} disabled={busy}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={busy}
              onClick={() =>
                void act(async () => {
                  await setAccountIcp(accountId, {
                    verdict,
                    reason: reason.trim() || null,
                  });
                  return `Verdict set: ${verdict}`;
                })
              }
            >
              Save
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <Field label="Verdict">
            <Select value={verdict} onChange={(event) => setVerdict(event.target.value as Verdict)}>
              {VERDICTS.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Why">
            <Input value={reason} maxLength={2000} placeholder="Optional for Target, worth saying for Non-target" onChange={(event) => setReason(event.target.value)} />
          </Field>
        </div>
      </Dialog>
    </div>
  );
}
