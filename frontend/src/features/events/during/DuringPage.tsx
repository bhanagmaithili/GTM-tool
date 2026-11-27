import { useState } from "react";

import { Button, ErrorState, Page, PageHeader, Segmented, Select, Spinner } from "@/shared/ui";

import { useEventChoices } from "./api";
import { CaptureForm } from "./CaptureForm";
import { CsvUpload } from "./CsvUpload";
import { DebriefPanel } from "./DebriefPanel";
import { GuestsPanel } from "./GuestsPanel";
import { ScanSection } from "./ScanSection";
import { SCAN_APP_URL } from "./scanApp";

type Tab = "capture" | "upload" | "guests" | "debrief";

/** /events/during: the booth team's phone screen (capture), the captain's expected guests, and the end-of-day debrief. Nothing here sends anything. */
export default function DuringPage() {
  const choices = useEventChoices();
  const [picked, setPicked] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("capture");
  if (choices.isLoading) return <Spinner />;
  if (choices.isError) {
    return (
      <Page>
        <PageHeader title="At the event" />
        <ErrorState title="Couldn't load the events. Try again." action={<Button size="sm" variant="secondary" onClick={() => void choices.refetch()}>Try again</Button>} />
      </Page>
    );
  }
  const today = choices.data?.today ?? [];
  const rest = (choices.data?.all ?? []).filter((event) => !today.some((one) => one.id === event.id));
  const eventId = picked ?? today[0]?.id ?? rest[0]?.id;
  const event = [...today, ...rest].find((one) => one.id === eventId);

  return (
    <Page>
      <PageHeader title="At the event" description={today.length ? "Defaults to the event on today." : "No event is on today. Pick one."} />
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-4 px-4 py-4">
        <Select aria-label="Event" className="h-11 text-base" value={eventId ?? ""} onChange={(e) => setPicked(e.target.value)}>
          {today.length ? (
            <optgroup label="On today">
              {today.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </optgroup>
          ) : null}
          {rest.length ? (
            <optgroup label="Other events">
              {rest.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </optgroup>
          ) : null}
          {!today.length && !rest.length ? (
            <option value="" disabled>
              No events yet
            </option>
          ) : null}
        </Select>
        <Segmented
          label="Screen"
          value={tab}
          onChange={setTab}
          options={[
            { value: "capture", label: "Capture" },
            { value: "upload", label: "Upload CSV" },
            { value: "guests", label: "Expected guests" },
            { value: "debrief", label: "Debrief" },
          ]}
        />
        {!eventId || !event ? <p className="text-fg-muted">There are no events yet.</p> : null}
        {eventId && event && tab === "capture" ? SCAN_APP_URL ? <ScanSection key={`scan-${eventId}`} eventId={eventId} eventName={event.name} /> : <CaptureForm key={eventId} eventId={eventId} eventName={event.name} /> : null}
        {eventId && event && tab === "upload" ? <CsvUpload key={eventId} eventId={eventId} eventName={event.name} /> : null}
        {eventId && tab === "guests" ? <GuestsPanel eventId={eventId} /> : null}
        {eventId && tab === "debrief" ? <DebriefPanel eventId={eventId} /> : null}
      </div>
    </Page>
  );
}
