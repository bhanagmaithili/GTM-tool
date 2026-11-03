import type { WatchtowerCard } from "@/shared/api/generated/model";
import type { Connector } from "./connections";

const BASE = {
  key: "watchtower" as const,
  title: "Watchtower (Chrome extension)",
  does: "Sends the LinkedIn steps you approve from your own LinkedIn, and brings your Sales Navigator alerts into the CRM.",
};

/** From what Watchtower last told the server, not this page (spec 42.1). Download is right on the card when there's a file to get. */
export function watchtowerConnector(card: WatchtowerCard | undefined): Connector {
  if (!card) return { ...BASE, tone: "gray", label: "Checking…", ready: false };
  // The row is narrow, so the button there just says Download. Its name, and the details panel's button, say what it is.
  const download = card.download_url ? { label: "Download Watchtower", short: "Download", kind: "download" as const, href: card.download_url } : undefined;
  const newer = card.update_available && download ? { action: { ...download, label: `Download Watchtower ${card.latest_version}`, short: `Download ${card.latest_version}` } } : {};
  switch (card.state) {
    case "not_installed":
      return { ...BASE, tone: "gray", label: "Not installed", ready: false, action: download ?? { label: "How to install", kind: "details" } };
    case "update_needed":
      return { ...BASE, tone: "amber", label: "Update needed", ready: false, action: download ?? { label: "How to update", kind: "details" } };
    case "off":
      return { ...BASE, tone: "gray", label: "LinkedIn sending off", ready: false, action: { label: "Why", kind: "details" } };
    case "not_running":
      return { ...BASE, tone: "amber", label: "Not running", ready: false, action: { label: "How to fix", kind: "details" } };
    case "resting":
      // Nothing's wrong: it isn't expected to check in outside working hours.
      return { ...BASE, tone: "gray", label: "Outside working hours", ready: true, ...newer };
    default:
      return { ...BASE, tone: "green", label: "Running", ready: true, ...newer };
  }
}

/** The old extension marks the page with its own version. Watchtower 0.3.4 and later mark it with theirs, which the server knows too. */
export function oldExtensionToo(marker: string | null, card: WatchtowerCard | undefined): boolean {
  return Boolean(marker) && marker !== card?.version;
}
