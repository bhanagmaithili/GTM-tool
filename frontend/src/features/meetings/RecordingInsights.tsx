import { ExternalLink, Mail, PlayCircle } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { Markdown } from "@/features/zippy/Markdown";
import type { MeetingDetail } from "@/shared/api/generated/model";
import { recordingUrl } from "@/shared/api/legacyMeetings";
import { Button, Tag, toast } from "@/shared/ui";
import { Block } from "./BriefSections";
import { useReach } from "@/features/reach/reach";
import { theirEmails } from "./followUp";
import { TalkSplit } from "./PastMeetingCard";
import { recordingInsights } from "./research";
import { errorText } from "./useMeetingActions";

/** What tl;dv captured: the summary, who spoke, tl;dv's notes, the action items and risks, a follow-up template and the
 * transcript. A calendar meeting shows its recording's; tl;dv's own copy of the call points back to the calendar meeting. */
export function RecordingInsights({ meeting: m }: { meeting: MeetingDetail }) {
  const reach = useReach();
  const [opening, setOpening] = useState(false);
  const insights = recordingInsights(m.recording);
  if (!m.has_recording && !insights) return null;
  const open = async () => {
    setOpening(true);
    try {
      // tl;dv's links expire within minutes, so a fresh one is fetched on each click.
      const { url } = await recordingUrl(m.recording_id ?? m.id);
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
        {m.source === "tldv" && m.twin_id ? (
          <p className="text-fg-muted">
            This is tl;dv's recording of a{" "}
            <Link to={`/meetings/${m.twin_id}`} className="font-medium text-accent hover:underline">
              calendar meeting
            </Link>
            , which has the prep and the result.
          </p>
        ) : null}
        {m.outcome.summary ? <p className="text-fg">{m.outcome.summary}</p> : null}
        {m.speakers.length ? (
          <div>
            <p className="mb-1 font-medium text-fg">
              Who spoke{m.duration_minutes ? <span className="font-normal text-fg-muted"> · {m.duration_minutes} min call</span> : null}
            </p>
            <TalkSplit speakers={m.speakers} />
          </div>
        ) : null}
        {m.notes ? (
          <details>
            <summary className="cursor-pointer font-medium text-fg">tl;dv's notes</summary>
            <div className="mt-1.5">
              <Markdown text={m.notes} />
            </div>
          </details>
        ) : null}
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
        {insights?.highlights.length && !m.notes ? (
          <div>
            <p className="font-medium text-fg">Highlights</p>
            <ul className="ml-4 list-disc space-y-0.5 text-fg-muted">
              {insights.highlights.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {/* On a deal the Deal Assistant writes the follow-up; this is only a template from the sync. */}
        {insights?.followUp && !m.deal ? (
          <div className="rounded-md bg-surface-raised p-2.5">
            <div className="mb-1 flex items-center gap-2">
              <p className="font-medium text-fg">A follow-up to start from</p>
              {to.length ? (
                <Button size="sm" className="ml-auto" onClick={() => reach.email({ to: to.join(", "), subject: `Following up: ${m.title}`, body: insights.followUp })}>
                  <Mail /> Email them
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
