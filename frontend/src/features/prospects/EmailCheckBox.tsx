import { useEffect, useState } from "react";

import { getEmailCheck, keepOldEmail, sendToEmailAnyway, skipMovedPerson, startEmailCheck, takeSuggestedEmail } from "@/shared/api/generated/email-check/email-check";
import type { EmailCheck } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useCanLookUp } from "@/shared/session/canLookUp";
import { Button, Spinner, toast } from "@/shared/ui";

const POLL_MS = 2000;

interface Props {
  contactId: string;
  check: EmailCheck;
  sendable: boolean;
  readOnly?: boolean;
  onChanged: () => void;
  onSkipped?: () => void;
}

/**
 * "Email may be wrong" when the address looks it, a way to check (admins only), and what the check found. It never stops the rep from
 * approving a good address, and what to do with a flagged one (send anyway, skip, keep, take the new one) stays the rep's to decide.
 */
export function EmailCheckBox({ contactId, check, sendable, readOnly, onChanged, onSkipped }: Props) {
  const [live, setLive] = useState(check);
  const [busy, setBusy] = useState(false);
  const canLookUp = useCanLookUp();
  const doubts = live.doubts ?? [];
  const state = live.state ?? "none";
  const open = !readOnly && !live.decision;

  useEffect(() => setLive(check), [check]);

  // A check takes seconds. Its answer arrives on its own, so this looks until it's there, and the server gives up after 3 minutes.
  useEffect(() => {
    if (state !== "checking") return;
    const timer = window.setInterval(() => {
      void getEmailCheck(contactId).then(
        (next) => {
          if (next.state === "checking") return;
          setLive(next);
          onChanged();
        },
        () => undefined,
      );
    }, POLL_MS);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contactId, state]);

  const act = async (work: () => Promise<EmailCheck>, fallback: string, done: () => void = onChanged) => {
    setBusy(true);
    try {
      setLive(await work());
      done();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const validate = () => void act(() => startEmailCheck(contactId), "The check didn't start");
  const canValidate = !readOnly && canLookUp && live.can_check;
  const sendAnyway = (
    <Button size="xs" disabled={busy} onClick={() => void act(() => sendToEmailAnyway(contactId), "That didn't work")}>
      Send anyway
    </Button>
  );

  return (
    <div data-tour="email-check" className="mt-1 flex flex-col gap-1.5 text-xs">
      {doubts.length ? (
        <div className="flex flex-col gap-1 rounded-md border border-warning bg-warning-soft px-2.5 py-2 text-fg">
          <p className="font-medium">Email may be wrong</p>
          <p className="break-words">{doubts.join(" ")}</p>
          {!sendable ? <p>Campaigns won't send to it as it stands.</p> : null}
          {canValidate && state !== "failed" ? (
            <div>
              <Button size="xs" disabled={busy} onClick={validate}>
                Validate email
              </Button>
            </div>
          ) : null}
        </div>
      ) : canValidate && state === "none" ? (
        <button type="button" disabled={busy} onClick={validate} className="self-start text-fg-muted underline hover:text-fg">
          Validate email
        </button>
      ) : null}

      {state === "checking" ? (
        <p className="flex items-center gap-1.5 text-fg-muted">
          <Spinner className="size-3" /> Checking...
        </p>
      ) : null}

      {state === "verified" ? <p className="text-success">Email checked{live.grade ? ` (grade ${live.grade})` : ""}</p> : null}

      {state === "different_email" && live.suggested_email ? (
        <div className="flex flex-col gap-1.5">
          <p className="break-words text-fg">
            Found a different address: <span className="font-medium">{live.suggested_email}</span>
            {live.grade ? ` (grade ${live.grade})` : ""}
          </p>
          {open ? (
            <div className="flex flex-wrap gap-1.5">
              <Button size="xs" variant="primary" disabled={busy} onClick={() => void act(() => takeSuggestedEmail(contactId), "That address wasn't saved")}>
                Use this one
              </Button>
              <Button size="xs" disabled={busy} onClick={() => void act(() => keepOldEmail(contactId), "That didn't work")}>
                Keep the old one
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}

      {state === "moved" && !live.decision ? (
        <div className="flex flex-col gap-1.5">
          <p className="break-words text-fg">Looks like they've moved{live.note ? `: ${live.note}` : "."}</p>
          {open ? (
            <div className="flex flex-wrap gap-1.5">
              <Button size="xs" variant="primary" disabled={busy} onClick={() => void act(() => skipMovedPerson(contactId), "Their campaign didn't end", onSkipped ?? onChanged)}>
                Skip this person
              </Button>
              {live.can_send_anyway ? sendAnyway : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {state === "unverified" && !live.decision ? (
        <div className="flex flex-col gap-1.5">
          <p className="break-words text-fg">Couldn't confirm this address.{live.note ? ` ${live.note}` : ""}</p>
          {open && live.can_send_anyway && !sendable ? <div>{sendAnyway}</div> : null}
        </div>
      ) : null}

      {state === "failed" ? (
        <p className="flex flex-wrap items-center gap-1.5 text-fg">
          The check didn't finish.
          {canValidate ? (
            <Button size="xs" disabled={busy} onClick={validate}>
              Try again
            </Button>
          ) : null}
        </p>
      ) : null}

      {live.decision === "kept_old" ? <p className="text-fg-muted">You kept this address.</p> : null}
      {live.decision === "send_anyway" ? <p className="text-fg-muted">You chose to send anyway.</p> : null}
    </div>
  );
}
