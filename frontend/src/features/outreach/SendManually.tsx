import { ExternalLink } from "lucide-react";
import { useState } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { sendOutreachDraftManually } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";
import { useWatchtowerGate } from "@/features/reach/WatchtowerUpdate";

/** The way out when every inbox is full today: Gmail's compose window, filled in. */
export function SendManually({ card, onOpened }: { card: DraftCard; onOpened: () => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const personal = card.send_via === "personal";
  const watchtower = useWatchtowerGate();
  const open = async () => {
    // Opened in the click, or the browser's popup blocker stops it.
    const tab = window.open("about:blank", "_blank");
    setBusy(true);
    try {
      const { url } = await sendOutreachDraftManually(card.id);
      if (tab) {
        tab.opener = null;
        tab.location.href = url;
      } else {
        window.location.assign(url);
      }
      setAsking(false);
      onOpened();
    } catch (error) {
      tab?.close();
      toast.error(isApiError(error) ? error.message : "Gmail didn't open");
    } finally {
      setBusy(false);
    }
  };
  if (personal) {
    return (
      <>
        <Button size="sm" disabled={busy} onClick={() => watchtower.pass() && void open()}>
          Open in Gmail <ExternalLink aria-hidden className="size-3" />
        </Button>
        {watchtower.notice}
      </>
    );
  }
  return (
    <>
      <Button size="sm" onClick={() => watchtower.pass() && setAsking(true)}>
        Send manually
      </Button>
      {watchtower.notice}
      <Dialog
        open={asking}
        onOpenChange={(next) => !next && setAsking(false)}
        title="Send this by hand?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setAsking(false)}>
              Wait for tomorrow
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void open()}>
              Open Gmail
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">This goes over the inbox's limit for today, which counts against its reputation. Gmail opens with the email filled in, and it's marked sent here a few minutes after it leaves.</p>
      </Dialog>
    </>
  );
}
