import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { markAccountNotAFitByRep, markAccountsNotAFitByRep, previewAccountNotAFitByRep } from "@/shared/api/generated/accounts/accounts";
import type { RepNotAFitPreview } from "@/shared/api/generated/model";
import { reviewProspect } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { removeNotAFitFromInstantly } from "@/shared/api/legacy";
import { Button, Dialog, Field, Segmented, Textarea, toast } from "@/shared/ui";

const MIN_REASON = 5;
type Scope = "person" | "account";

interface Props {
  /** The account, when there is one: the whole account is a choice then. */
  account?: { id: string; name?: string | null } | null;
  /** The person marked, when it started from a person. Without one it's the whole account. */
  person?: { id: string; name: string } | null;
  /** Several accounts picked on the Accounts list: each whole account, with one reason. */
  accounts?: string[];
  onClose: () => void;
  onDone?: () => void;
}

const plural = (count: number, one: string) => `${count} ${one}${count === 1 ? "" : "s"}`;

/**
 * A rep saying Not a fit: this person, or the whole account, and why. Nothing ends a campaign (Rakesh's rule): steps are
 * held, and stopping campaigns is Pause, which Annie reviews. My Day's Review & send cards use this too.
 */
export function RepNotAFitDialog({ account, person, accounts, onClose, onDone }: Props) {
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<Scope>(person ? "person" : "account");
  const [reason, setReason] = useState("");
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

  const ready = reason.trim().length >= MIN_REASON;

  const submit = async () => {
    setBusy(true);
    try {
      if (accounts?.length) {
        const result = await markAccountsNotAFitByRep({ ids: accounts, reason: reason.trim() });
        toast.success(`${plural(result.changed, "account")} marked Not a fit: ${plural(result.prospects_rejected, "prospect")} rejected, their steps held. Annie decides what happens next.`, {
          description: result.skipped?.length ? result.skipped.map((item) => `${item.company}: ${item.reason}`).join(" ") : undefined,
        });
        // Their people come out of Instantly too; an account that wasn't marked refuses, and that's fine.
        await Promise.allSettled(accounts.map((id) => removeNotAFitFromInstantly(id)));
      } else if (whole && account) {
        const marked = await markAccountNotAFitByRep(account.id, { reason: reason.trim() });
        toast.success(`${accountName} marked Not a fit: ${plural(marked.prospects_rejected, "prospect")} rejected, their steps held. Annie decides what happens next.`);
        if (touches?.in_instantly) {
          try {
            await removeNotAFitFromInstantly(account.id);
          } catch {
            toast.error("It's marked Not a fit, but taking its people out of Instantly didn't go through. Tell an admin, so they can take them out.");
          }
        }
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

  const many = accounts?.length ?? 0;
  const who = touches ? `${touches.people} ${touches.people === 1 ? "person" : "people"}` : "Everyone";
  const what = many
    ? `Everyone at ${plural(many, "account")} is rejected with this reason, and their campaign steps are held: nothing more goes to them. Campaigns are not ended; to stop them, use Pause. Their people come out of Instantly too. Annie then reassigns each account or drops it. One with a live deal, or not yours, is left and named.`
    : whole
    ? `${who} at ${accountName} ${touches?.people === 1 ? "is" : "are"} rejected with this reason, and their campaign steps are held: nothing more goes to them. Campaigns are not ended; to stop them, use Pause. Annie then reassigns the account or drops it.`
    : `${person?.name ?? "They"} ${person ? "is" : "are"} rejected with this reason, and their campaign steps are held: nothing more goes to them. Their campaign is not ended; to stop it, use Pause.`;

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
            {many ? `Mark ${plural(many, "account")} Not a fit` : whole ? "Mark the account Not a fit" : "Mark them Not a fit"}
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
              { value: "account", label: "The whole account" },
            ]}
          />
        ) : null}
        <Field label="Why" hint={reason.trim().length < MIN_REASON ? "A few words, so the next person knows" : undefined}>
          <Textarea rows={3} maxLength={500} value={reason} placeholder="For example: no services team, or too small" onChange={(event) => setReason(event.target.value)} />
        </Field>
        {whole && touches?.in_instantly ? <p className="text-sm text-fg">Also removed from Instantly.</p> : null}
      </div>
    </Dialog>
  );
}
