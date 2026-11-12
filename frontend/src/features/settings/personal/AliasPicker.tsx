import { useQuery } from "@tanstack/react-query";
import { AtSign } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { AliasOptions, InboxesOverview } from "@/shared/api/generated/model";
import { addOutreachAlias, getOutreachAliases } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { gmailConnectUrl, gmailStatus } from "@/shared/api/legacyWork";
import { Button, Dialog, Skeleton, toast } from "@/shared/ui";

function Choices({ found, busy, onPick }: { found: AliasOptions; busy: boolean; onPick: (address: string) => void }) {
  const [allowing, setAllowing] = useState(false);
  if (found.state === "needs_consent") {
    const allow = async () => {
      setAllowing(true);
      try {
        window.location.assign((await gmailConnectUrl()).url);
      } catch {
        toast.error("Google didn't open");
        setAllowing(false);
      }
    };
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="text-sm text-fg">{found.note}</p>
        <Button variant="primary" disabled={allowing} onClick={() => void allow()}>
          {allowing ? "Opening Google…" : "Allow sending"}
        </Button>
      </div>
    );
  }
  if (found.state !== "ready") {
    return (
      <p className="text-sm text-fg">
        {found.note}{" "}
        {found.state === "no_mailbox" ? (
          <Link to="/settings/email" className="font-medium text-accent hover:underline">
            Go to Connections
          </Link>
        ) : null}
      </p>
    );
  }
  const options = found.options ?? [];
  const mailboxes = found.mailboxes?.length ? found.mailboxes : found.main_email ? [found.main_email] : [];
  if (!options.length) return <p className="text-sm text-fg">Gmail lists no aliases for {mailboxes.join(" or ")}. Add one in Gmail under Settings &gt; Accounts &gt; Send mail as, then come back.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle" data-tour="alias-options">
      {options.map((option) => (
        <li key={option.address} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <div className={option.usable ? "min-w-0" : "min-w-0 opacity-60"}>
            <p className="text-sm font-medium break-all text-fg">{option.address}</p>
            {option.usable ? (option.display_name ? <p className="text-xs text-fg-muted">Sends as {option.display_name}</p> : null) : <p className="text-xs text-fg-muted">{option.reason}</p>}
            {/* With more than one mailbox read, each alias says whose it is. */}
            {mailboxes.length > 1 && option.through ? <p className="text-xs text-fg-subtle">Alias of {option.through}</p> : null}
          </div>
          {option.usable ? (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => onPick(option.address)}>
              Use this alias
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** "Use an alias of a mailbox I've connected" (spec 49.3): an outreach identity with no second Google login. The mailbox is any the rep connected:
 * one in Connections (beacon.li, or beaconli.com say), or an outreach inbox with its own Google login (`hasInbox`). Rakesh, 12 Nov. */
export function AliasPicker({ blocked, hasInbox = false, onAdded }: { blocked: string | null | undefined; hasInbox?: boolean; onAdded: (next: InboxesOverview) => void }) {
  const status = useQuery({ queryKey: ["gmail-status"], queryFn: gmailStatus, staleTime: 5 * 60_000 });
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const found = useQuery({ queryKey: ["outreach-aliases"], queryFn: () => getOutreachAliases(), enabled: open, staleTime: 0 });
  if (status.isLoading) return null;
  if (!status.data?.connected && !hasInbox) {
    return (
      <p className="text-sm text-fg-muted">
        To send from an alias of a mailbox of yours: reconnect your mailbox first.{" "}
        <Link to="/settings/email" className="font-medium text-accent hover:underline">
          Go to Connections
        </Link>
      </p>
    );
  }
  const pick = async (address: string) => {
    setBusy(true);
    try {
      onAdded(await addOutreachAlias({ address }));
      const through = found.data?.options?.find((option) => option.address === address)?.through;
      toast.success(`${address} added`, { description: `It sends through ${through ?? "your mailbox"}, with its own cap and counts.` });
      setOpen(false);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That alias wasn't added");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button data-tour="alias-connect" data-setting="send-outreach-from-an-alias" disabled={Boolean(blocked)} title={blocked ?? undefined} onClick={() => setOpen(true)}>
        <AtSign aria-hidden className="size-4" /> Use an alias of a mailbox I've connected
      </Button>
      <Dialog open={open} onOpenChange={setOpen} title="Send outreach from an alias" description={`Aliases Gmail has for ${found.data?.mailboxes?.length ? found.data.mailboxes.join(" and ") : (status.data?.email_address ?? "your mailbox")}. Only a verified one on an outreach domain can be used.`}>
        {found.isLoading ? <Skeleton className="h-24" /> : found.data ? <Choices found={found.data} busy={busy} onPick={(address) => void pick(address)} /> : <p className="text-sm text-danger">{isApiError(found.error) ? found.error.message : "Gmail couldn't be read."}</p>}
      </Dialog>
    </>
  );
}
