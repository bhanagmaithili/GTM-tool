import { Download, Play } from "lucide-react";
import { useState } from "react";

import { useTraining } from "@/features/training/TrainingProvider";
import { reportWatchtowerDownloadTrouble } from "@/shared/api/generated/linkedin-send/linkedin-send";
import type { SalesNavLine, WatchtowerCard } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, toast } from "@/shared/ui";

const TRAININGS = [
  { id: "rep-watchtower", title: "Set up Watchtower" },
  { id: "rep-linkedin-sending", title: "Send your LinkedIn steps and let Watchtower check them" },
];

/** One line on how it's doing, in words. */
function statusLine(card: WatchtowerCard): string {
  const seen = card.checked_in_at ? `Checked in ${formatRelative(card.checked_in_at)}` : "Never checked in";
  switch (card.state) {
    case "not_installed":
      return "The CRM hasn't heard from Watchtower in this browser yet. Install it, then open the CRM once, signed in as yourself.";
    case "update_needed":
      return `You're on ${card.version ?? "an older version"}, and the CRM needs ${card.min_version}. Until you update, you can't approve or send emails or LinkedIn messages from the CRM.`;
    case "off":
      return `${seen} · ${card.version}. ${card.off_reason ?? ""}`.trim();
    case "not_running":
      return `${seen}. Open Chrome, then the pinned Watchtower tab, and keep the window open.`;
    case "resting":
      return `${seen} · ${card.version}. It checks ${card.hours} on weekdays.`;
    default:
      return `${seen} · ${card.version} · checking ${card.hours} · ${card.connects_today} of ${card.connect_cap} invitations today`;
  }
}

function salesNavText(line: SalesNavLine): string {
  const synced = line.last_sync_at ? `last sync ${formatRelative(line.last_sync_at)}` : "not synced yet";
  const calibrated = line.calibrated ? "calibration received" : "no calibration yet";
  const saving = line.saves_on ? "lead saving on" : "lead saving off (turned on by an admin after your calibration is checked)";
  return `Sales Navigator: ${synced} · ${calibrated} · ${saving}`;
}

function DownloadBlock({ card }: { card: WatchtowerCard }) {
  const [told, setTold] = useState(false);
  if (!card.download_url) return <p className="text-xs text-fg-muted">No download link yet. Ask an admin.</p>;
  const tell = async () => {
    try {
      await reportWatchtowerDownloadTrouble();
      setTold(true);
      toast.success("Admins have been told");
    } catch {
      toast.error("That didn't send. Ask an admin to share the Watchtower file with Beacon.li.");
    }
  };
  return (
    <div className="flex flex-col gap-1.5">
      <Button asChild variant="primary" className="self-start">
        <a href={card.download_url} rel="noreferrer">
          <Download aria-hidden /> Download Watchtower{card.latest_version ? ` ${card.latest_version}` : ""}
        </a>
      </Button>
      {card.whats_new ? <p className="text-xs break-words text-fg-muted">What's new: {card.whats_new}</p> : null}
      <p className="text-xs text-fg-muted">
        Download didn't start? Ask an admin to share the Watchtower file with Beacon.li.{" "}
        <button type="button" disabled={told} onClick={() => void tell()} className="text-accent hover:underline disabled:text-fg-subtle disabled:no-underline">
          {told ? "Told" : "Tell them"}
        </button>
      </p>
    </div>
  );
}

/** Settings → Connections → Watchtower: how it's doing, the file, and how to set it up (spec 42.2). */
export function WatchtowerDetails({ card, oldExtension }: { card: WatchtowerCard | undefined; oldExtension: boolean }) {
  const { run } = useTraining();
  if (!card) return <p className="text-sm text-fg-muted">Checking…</p>;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="break-words text-fg">{statusLine(card)}</p>
      {card.update_available ? <p className="text-xs text-fg-muted">{`Version ${card.latest_version} is out.`}</p> : null}
      {card.salesnav ? <p className="break-words text-xs text-fg-muted">{salesNavText(card.salesnav)}</p> : null}
      {oldExtension ? <p className="break-words text-xs text-warning">An older Beacon extension is also installed. Watchtower replaces it; remove the old one from chrome://extensions.</p> : null}
      <DownloadBlock card={card} />
      <ol className="ml-4 flex list-decimal flex-col gap-1 text-xs break-words text-fg-muted">
        <li>Download Watchtower, above.</li>
        <li>Unzip it to a folder you'll keep. In Chrome open chrome://extensions, turn on Developer mode, click Load unpacked and choose the folder. Pin Watchtower.</li>
        <li>Open the CRM once, signed in as yourself (not in View as), so Watchtower connects.</li>
        <li>LinkedIn checking: click Turn on in Watchtower, choose your working time zone, keep the pinned tab open and the window not minimised.</li>
        <li>Sales Navigator: open Sales Navigator Home (Watchtower makes the "Beacon Watch" lead list if it's missing), click First run: Calibrate, then Sync now each morning.</li>
        <li>To update: download the new version, replace the folder's contents, then click the reload arrow on Watchtower in chrome://extensions.</li>
      </ol>
      <div className="flex flex-wrap gap-2">
        {TRAININGS.map((training) => (
          <Button key={training.id} size="sm" variant="ghost" onClick={() => void run(training.id, "let_me_try")}>
            <Play aria-hidden className="size-3.5" /> {training.title}
          </Button>
        ))}
      </div>
    </div>
  );
}
