import { Download } from "lucide-react";
import { useState } from "react";

import { useGetMyLinkedinSend } from "@/shared/api/generated/linkedin-send/linkedin-send";
import type { SendForMe } from "@/shared/api/generated/model";
import { Button, Dialog } from "@/shared/ui";

/** What an old Watchtower stops, and how to fix it, with the file right there. */
export function WatchtowerUpdateSteps({ mine }: { mine: SendForMe }) {
  return (
    <div className="flex flex-col gap-2 text-sm text-fg">
      <p className="break-words">
        You're on {mine.version ?? "an older version"}, and the CRM needs {mine.min_version}. Until you update, you can't approve or send emails or LinkedIn messages from the CRM.
      </p>
      <ol className="ml-4 list-decimal text-fg-muted">
        <li>Download the new version.</li>
        <li>Unzip it and replace what's in your Watchtower folder.</li>
        <li>In chrome://extensions, click the reload arrow on Watchtower.</li>
      </ol>
      {mine.download_url ? (
        <>
          <Button asChild variant="primary" className="self-start">
            <a href={mine.download_url} rel="noreferrer">
              <Download aria-hidden /> Download Watchtower
            </a>
          </Button>
          <p className="text-xs text-fg-muted">Download didn't start? Ask an admin to share the Watchtower file with Beacon.li.</p>
        </>
      ) : (
        <p className="text-xs text-fg-muted">There's no download link set yet. Ask an admin to add it in Settings, under LinkedIn sending.</p>
      )}
    </div>
  );
}

/**
 * Stops a send when this rep's Watchtower is out of date, whichever channel it's on. The server refuses it too, so this is only the
 * nicer way of being told. `pass` is false when it stopped them, and `notice` is what to show for that.
 */
export function useWatchtowerGate() {
  const mine = useGetMyLinkedinSend({ query: { staleTime: 5 * 60_000 } });
  const [stopped, setStopped] = useState(false);
  const data = mine.data?.update_required ? mine.data : null;
  const notice =
    stopped && data ? (
      <Dialog
        open
        onOpenChange={(open) => !open && setStopped(false)}
        title={`Update Watchtower to ${data.min_version} first`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setStopped(false)}>
              Not now
            </Button>
            <Button loading={mine.isFetching} onClick={() => void mine.refetch()}>
              I've updated
            </Button>
          </>
        }
      >
        <WatchtowerUpdateSteps mine={data} />
      </Dialog>
    ) : null;
  return {
    pass: () => {
      if (data) setStopped(true);
      return !data;
    },
    notice,
  };
}
