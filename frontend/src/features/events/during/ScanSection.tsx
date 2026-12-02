import { useEffect, useRef } from "react";

import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

import { useCapture } from "./api";
import { SCAN_APP_URL } from "./scanApp";
import { leadFrom } from "./scanLead";

/** The badge scanner inside Booth capture. A lead saved there is saved here too, as an event lead through the same route as the typed form (so it shows on the event's Leads tab and the Lead Inbox).
 * Only messages from the scanner's own page, sent by that frame, are acted on. The page is the CRM's own static page by default (scanApp.ts); with its address cleared nothing is shown. */
export function ScanSection({ eventId, eventName, url = SCAN_APP_URL }: { eventId: string; eventName: string; url?: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const capture = useCapture(eventId);
  const origin = url ? new URL(url, window.location.origin).origin : "";
  const tell = (message: unknown) => frame.current?.contentWindow?.postMessage(message, origin);

  useEffect(() => {
    if (!origin) return;
    const listen = (event: MessageEvent) => {
      if (event.origin !== origin || event.source !== frame.current?.contentWindow) return;
      const body = leadFrom(event.data);
      if (!body) return;
      capture.mutate(body, {
        onSuccess: () => { tell({ type: "crm-result", ok: true, message: `Also saved to ${eventName} in the CRM.` }); toast.success(`${body.name} saved to ${eventName}.`); },
        onError: (problem) => { const message = isApiError(problem) ? problem.message : "The CRM didn't save that lead."; tell({ type: "crm-result", ok: false, message }); toast.error(message); },
      });
    };
    window.addEventListener("message", listen);
    return () => window.removeEventListener("message", listen);
  });

  if (!origin) return null;
  return (
    <section aria-label="Scan a badge" className="flex flex-col items-center gap-2 text-center">
      <h2 className="text-sm font-semibold">Scan a badge</h2>
      <p className="text-sm text-fg-muted">Scan a badge or take a photo of it. The lead is saved to {eventName} when you save it here.</p>
      <iframe ref={frame} title="Badge scanner" src={url} allow="camera" referrerPolicy="origin" onLoad={() => tell({ type: "set-event", name: eventName })} className="mx-auto h-[44rem] w-full max-w-md rounded-lg border border-line-subtle bg-surface" />
    </section>
  );
}
