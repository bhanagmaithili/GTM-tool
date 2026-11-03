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
  if (!options.length) return <p className="text-sm text-fg">Gmail lists no aliases for {found.main_email}. Add one in Gmail under Settings &gt; Accounts &gt; Send mail as, then come back.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle" data-tour="alias-options">
      {options.map((option) => (
        <li key={option.address} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <div className={option.usable ? "min-w-0" : "min-w-0 opacity-60"}>
            <p className="text-sm font-medium break-all text-fg">{option.address}</p>
            {option.usable ? (option.display_name ? <p className="text-xs text-fg-muted">Sends as {option.display_name}</p> : null) : <p className="text-xs text-fg-muted">{option.reason}</p>}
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

/** "Use an alias of my beacon.li mailbox" (spec 49.3): an outreach identity with no second Google login, offered once the main mailbox is connected. */
export function AliasPicker({ blocked, onAdded }: { blocked: string | null | undefined; onAdded: (next: InboxesOverview) => void }) {
  const status = useQuery({ queryKey: ["gmail-status"], queryFn: gmailStatus, staleTime: 5 * 60_000 });
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const found = useQuery({ queryKey: ["outreach-aliases"], queryFn: () => getOutreachAliases(), enabled: open, staleTime: 0 });
  if (status.isLoading) return null;
  if (!status.data?.connected) {
    return (
      <p className="text-sm text-fg-muted">
        To send from an alias of your beacon.li mailbox: reconnect your mailbox first.{" "}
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
      toast.success(`${address} added`, { description: "It sends through your main mailbox, with its own cap and counts." });
      setOpen(false);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That alias wasn't added");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button data-tour="alias-connect" disabled={Boolean(blocked)} title={blocked ?? undefined} onClick={() => setOpen(true)}>
        <AtSign aria-hidden className="size-4" /> Use an alias of my beacon.li mailbox
      </Button>
      <Dialog open={open} onOpenChange={setOpen} title="Send outreach from an alias" description={`Aliases Gmail has for ${status.data.email_address ?? "your mailbox"}. Only a verified one on an outreach domain can be used.`}>
        {found.isLoading ? <Skeleton className="h-24" /> : found.data ? <Choices found={found.data} busy={busy} onPick={(address) => void pick(address)} /> : <p className="text-sm text-danger">{isApiError(found.error) ? found.error.message : "Gmail couldn't be read."}</p>}
      </Dialog>
    </>
  );
}
