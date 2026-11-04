import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { markAccountNotAFitByRep, previewAccountNotAFitByRep } from "@/shared/api/generated/accounts/accounts";
import type { RepNotAFitPreview, StopPreview } from "@/shared/api/generated/model";
import { previewStopForAccount, stopForAccount } from "@/shared/api/generated/outreach/outreach";
import { reviewProspect } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { removeNotAFitFromInstantly } from "@/shared/api/legacy";
import { Button, Dialog, Field, Segmented, Switch, Textarea, toast } from "@/shared/ui";

const MIN_REASON = 5;
type Scope = "person" | "account";

interface Props {
  /** The account, when there is one: the whole account is a choice then. */
  account?: { id: string; name?: string | null } | null;
  /** The person marked, when it started from a person. Without one it's the whole account. */
  person?: { id: string; name: string } | null;
  onClose: () => void;
  onDone?: () => void;
}

const plural = (count: number, one: string) => `${count} ${one}${count === 1 ? "" : "s"}`;

/**
 * A rep saying Not a fit: this person, or the whole account, and why. Nothing ends a campaign by itself (Rakesh's rule):
 * steps are held. "Stop for this account" is the rep's own choice, and lists what it will stop before it does.
 */
export function RepNotAFitDialog({ account, person, onClose, onDone }: Props) {
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<Scope>(person ? "person" : "account");
  const [reason, setReason] = useState("");
  const [stop, setStop] = useState(false);
  const [preview, setPreview] = useState<StopPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [touches, setTouches] = useState<RepNotAFitPreview | null>(null);
  const whole = scope === "account" && Boolean(account);
  const accountName = account?.name || "this account";

  useEffect(() => {
    if (!whole || !account || touches) return;
    let live = true;
    previewAccountNotAFitByRep(account.id)
      .then((found) => live && setTouches(found))
      .catch(() => undefined); // Only fills in the counts; the rest of the confirmation stands without them.
    return () => {
      live = false;
    };
  }, [account, touches, whole]);

  useEffect(() => {
    if (!stop || !account || preview) return;
    let live = true;
    previewStopForAccount(account.id)
      .then((found) => live && setPreview(found))
      .catch((error) => {
        toast.error(isApiError(error) ? error.message : "Couldn't list its campaigns");
        setStop(false);
      });
    return () => {
      live = false;
    };
  }, [account, preview, stop]);

  const ending = preview?.lines.filter((line) => line.yours) ?? [];
  const staying = (preview?.lines.length ?? 0) - ending.length;
  const ready = reason.trim().length >= MIN_REASON && (!whole || !stop || preview !== null);

  const submit = async () => {
    setBusy(true);
    try {
      if (whole && account) {
        const marked = await markAccountNotAFitByRep(account.id, { reason: reason.trim() });
        let message = `${accountName} marked Not a fit: ${plural(marked.prospects_rejected, "prospect")} rejected, their steps held. Annie decides what happens next.`;
        if (stop) {
          const stopped = await stopForAccount(account.id);
          message += ` ${plural(stopped.done, "campaign")} stopped.`;
        }
        if (touches?.in_instantly) {
          try {
            await removeNotAFitFromInstantly(account.id);
          } catch {
            toast.error("It's marked Not a fit, but taking its people out of Instantly didn't go through. Tell an admin, so they can take them out.");
          }
        }
        toast.success(message);
      } else if (person) {
        toast.success((await reviewProspect(person.id, { decision: "reject", reason: reason.trim() })).detail);
      }
      void queryClient.invalidateQueries({ predicate: (query) => /\/api\/v2\/(prospects|accounts|outreach)/.test(String(query.queryKey[0])) });
      onDone?.();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };

  const what = whole
    ? `${touches ? `${touches.people} ${touches.people === 1 ? "person" : "people"}` : "Everyone"} at ${accountName} ${touches?.people === 1 ? "is" : "are"} rejected with this reason, and their campaign steps are held: nothing more goes to them. ${stop ? "The campaigns listed below end now." : "Their campaigns are not ended."} Annie then reassigns the account or drops it.`
    : `${person?.name ?? "They"} ${person ? "is" : "are"} rejected with this reason, and their campaign steps are held: nothing more goes to them. Their campaign is not ended.`;

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !busy && onClose()}
      title="Not a fit"
      description={what}
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} disabled={!ready} onClick={() => void submit()}>
            {whole ? (stop && ending.length ? `Mark Not a fit and stop ${plural(ending.length, "campaign")}` : "Mark the account Not a fit") : "Mark them Not a fit"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {person && account ? (
          <Segmented
            label="Who isn't a fit"
            value={scope}
            onChange={setScope}
            options={[
              { value: "person", label: `Just ${person.name}` },
              { value: "account", label: `The whole account` },
            ]}
          />
        ) : null}
        <Field label="Why" hint={reason.trim().length < MIN_REASON ? "A few words, so the next person knows" : undefined}>
          <Textarea rows={3} maxLength={500} value={reason} placeholder="For example: no services team, or too small" onChange={(event) => setReason(event.target.value)} />
        </Field>
        {whole && touches?.in_instantly ? <p className="text-sm text-fg">Also removed from Instantly.</p> : null}
        {whole ? (
          <div className="flex flex-col gap-2 rounded-lg border border-line p-3">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>Stop for this account: end its campaigns now</span>
              <Switch label="Stop for this account" checked={stop} onChange={setStop} />
            </label>
            {stop ? (
              preview === null ? (
                <p className="text-sm text-fg-muted">Listing its campaigns…</p>
              ) : ending.length ? (
                <ul className="flex flex-col gap-1 text-sm">
                  {ending.map((line) => (
                    <li key={line.enrollment_id}>
                      {line.person}: {line.campaign}, step {line.step}
                      {line.status === "paused" ? " (paused)" : ""}
                    </li>
                  ))}
                  {staying ? <li className="text-fg-muted">{plural(staying, "campaign")} stay: they aren't yours to stop.</li> : null}
                </ul>
              ) : (
                <p className="text-sm text-fg-muted">{staying ? `${plural(staying, "campaign")} here, none of them yours to stop.` : "No campaign is running here."}</p>
              )
            ) : null}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
