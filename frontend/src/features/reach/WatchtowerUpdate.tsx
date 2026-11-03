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
  // They've said they updated and the CRM still sees the old version. It can be a few minutes behind, or the download can be the old one.
  const [stillOld, setStillOld] = useState(false);
  const data = mine.data?.update_required ? mine.data : null;
  const close = () => {
    setStopped(false);
    setStillOld(false);
  };
  const notice =
    stopped && data ? (
      <Dialog
        open
        onOpenChange={(open) => !open && close()}
        title={`Update Watchtower to ${data.min_version} first`}
        footer={
          <>
            <Button variant="ghost" onClick={close}>
              Not now
            </Button>
            <Button loading={mine.isFetching} onClick={() => void mine.refetch().then(() => setStillOld(true))}>
              I've updated
            </Button>
          </>
        }
      >
        <WatchtowerUpdateSteps mine={data} />
        {stillOld ? (
          <p role="status" className="mt-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
            The CRM still sees {data.version ?? "an older version"}, so this stays blocked. Watchtower reports its version when it next checks in, within about 5 minutes of reloading it. If it still says {data.version ?? "that"} after that, the download may be an old file: ask an admin to replace it.
          </p>
        ) : null}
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
