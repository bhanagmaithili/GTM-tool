import { ExternalLink, Mail, PlayCircle } from "lucide-react";
import { useState } from "react";

import type { MeetingDetail } from "@/shared/api/generated/model";
import { recordingUrl } from "@/shared/api/legacyMeetings";
import { Button, Tag, toast } from "@/shared/ui";
import { Block } from "./BriefSections";
import { gmailDraft, theirEmails } from "./followUp";
import { recordingInsights } from "./research";
import { errorText } from "./useMeetingActions";

/** What tl;dv captured: its summary, the action items, highlights and risks, a follow-up draft and the transcript. */
export function RecordingInsights({ meeting: m }: { meeting: MeetingDetail }) {
  const [opening, setOpening] = useState(false);
  const insights = recordingInsights(m.recording);
  if (!m.has_recording && !insights) return null;
  const open = async () => {
    setOpening(true);
    try {
      // tl;dv's links expire within minutes, so a fresh one is fetched on each click.
      const { url } = await recordingUrl(m.id);
      if (url && /^https?:\/\//.test(url)) window.open(url, "_blank", "noopener");
      else toast.error("tl;dv didn't return a link to play");
    } catch (error) {
      toast.error(errorText(error, "The recording didn't open"));
    } finally {
      setOpening(false);
    }
  };
  const to = theirEmails(m.attendees);
  return (
    <Block
      title="From the recording"
      hint="tl;dv"
      action={
        <>
          {m.recording_page ? (
            <Button asChild size="sm" variant="ghost">
              <a href={m.recording_page} target="_blank" rel="noreferrer">
                <ExternalLink /> tl;dv page
              </a>
            </Button>
          ) : null}
          <Button size="sm" loading={opening} onClick={() => void open()}>
            <PlayCircle /> Play
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 rounded-lg border border-line p-3 text-sm">
        {m.outcome.summary ? <p className="text-fg">{m.outcome.summary}</p> : null}
        {insights?.sentiment ? (
          <p>
            <span className="text-fg-muted">Sentiment:</span> <Tag>{insights.sentiment}</Tag>
          </p>
        ) : null}
        {insights?.actionItems.length ? (
          <div>
            <p className="font-medium text-fg">Action items</p>
            <ul className="ml-4 list-disc space-y-0.5">
              {insights.actionItems.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {insights?.risks.length ? (
          <div>
            <p className="font-medium text-danger">Risks</p>
            <ul className="ml-4 list-disc space-y-0.5">
              {insights.risks.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {insights?.highlights.length ? (
          <div>
            <p className="font-medium text-fg">Highlights</p>
            <ul className="ml-4 list-disc space-y-0.5 text-fg-muted">
              {insights.highlights.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {insights?.followUp ? (
          <div className="rounded-md bg-surface-raised p-2.5">
            <div className="mb-1 flex items-center gap-2">
              <p className="font-medium text-fg">Follow-up tl;dv drafted</p>
              {to.length ? (
                <Button asChild size="sm" className="ml-auto">
                  <a href={gmailDraft({ to, subject: `Following up: ${m.title}`, body: insights.followUp })} target="_blank" rel="noreferrer">
                    <Mail /> Open in Gmail
                  </a>
                </Button>
              ) : null}
            </div>
            <p className="whitespace-pre-line text-fg-muted">{insights.followUp}</p>
          </div>
        ) : null}
        {insights?.transcript ? (
          <details>
            <summary className="cursor-pointer font-medium text-fg">Transcript</summary>
            <p className="mt-1.5 max-h-80 overflow-y-auto whitespace-pre-line text-fg-muted">{insights.transcript}</p>
          </details>
        ) : null}
      </div>
    </Block>
  );
}
