import { AlertTriangle, Mic, Pause, Play, RefreshCw, RotateCcw, Sparkles, Square } from "lucide-react";

import type { PicklistOption } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { labelOf } from "@/shared/lib/picklists";
import { Button, Spinner, Tag } from "@/shared/ui";
import { Transcript } from "./Transcript";
import type { Recorder } from "./useRecorder";

const STAGES: Record<string, string> = {
  uploaded: "Queued for transcription…",
  transcribing: "Transcribing with Whisper…",
  classifying: "Suggesting a disposition…",
};

// A stepped level meter: enough to see the mic hears speech.
const METER = [1, 2, 3, 4, 5, 6, 7, 8];
const BAR_HEIGHTS: Record<number, string> = { 1: "h-1", 2: "h-1.5", 3: "h-2", 4: "h-2", 5: "h-2.5", 6: "h-2.5", 7: "h-3", 8: "h-3" };

function clock(seconds: number): string {
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

interface Props {
  recorder: Recorder;
  dispositions: PicklistOption[] | undefined;
  subject: "prospect" | "deal";
  onUseSuggestion: (disposition: string, summary: string) => void;
}

/** Record the call through the laptop mic; the transcript and an AI disposition follow. */
export function CallRecorder({ recorder: r, dispositions, subject, onUseSuggestion }: Props) {
  if (!r.consentAt) {
    return (
      <section
        aria-labelledby="recording-notice"
        className={cn("rounded-lg border bg-warning-soft p-3 text-sm", r.nudge ? "border-warning ring-2 ring-warning/30" : "border-warning/40")}
      >
        <h3 id="recording-notice" className="flex items-center gap-1.5 font-medium text-fg">
          <AlertTriangle aria-hidden className="size-4 text-warning" /> Before you record a call
        </h3>
        <p className="mt-1 text-fg-muted">
          Tell the person you&apos;re calling that the call is recorded and transcribed, and get their agreement where the law requires it. The
          recording and transcript are saved with this {subject}.
        </p>
        {r.nudge ? (
          <p role="status" className="mt-1 font-medium text-warning">
            Recording didn&apos;t start: confirm this notice first.
          </p>
        ) : null}
        <Button size="sm" className="mt-2" onClick={r.acknowledge}>
          I understand
        </Button>
      </section>
    );
  }

  const data = r.recording;
  return (
    <section aria-label="Call recording" className="rounded-lg border border-line bg-surface-raised p-3 text-sm">
      {r.phase === "idle" ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => void r.start()}>
            <Mic /> Record this call
          </Button>
          <span className="text-xs text-fg-muted">Speakerphone on: the laptop mic hears both sides.</span>
        </div>
      ) : null}

      {r.phase === "recording" ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn("size-2.5 rounded-full", r.paused ? "bg-fg-subtle" : "animate-pulse bg-danger")} aria-hidden />
          <span className="font-medium text-fg tabular-nums">{clock(r.elapsed)}</span>
          <span className="text-xs text-fg-muted">{r.paused ? "Paused" : "Recording"}</span>
          <span aria-hidden className="flex h-3 items-end gap-0.5">
            {METER.map((step) => (
              <span key={step} className={cn("w-1 rounded-sm", BAR_HEIGHTS[step], !r.paused && r.level >= step / METER.length ? "bg-success" : "bg-line")} />
            ))}
          </span>
          <span className="flex-1" />
          <Button size="sm" variant="ghost" onClick={r.paused ? r.resume : r.pause}>
            {r.paused ? <Play /> : <Pause />} {r.paused ? "Resume" : "Pause"}
          </Button>
          <Button size="sm" onClick={() => void r.stop().catch(() => undefined)}>
            <Square /> Stop &amp; save
          </Button>
        </div>
      ) : null}

      {r.silent && r.phase === "recording" ? (
        <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 rounded-md bg-surface p-2">
          <span className="text-fg">No voice for 25 seconds. Did they pick up?</span>
          <Button size="sm" variant="ghost" onClick={() => void r.stop(true)}>
            End call (no answer)
          </Button>
          <Button size="sm" variant="ghost" onClick={r.keepGoing}>
            Keep going
          </Button>
        </div>
      ) : null}

      {r.phase === "uploading" || r.phase === "processing" ? (
        <p className="flex items-center gap-2 text-fg-muted" role="status">
          <Spinner /> {r.phase === "uploading" ? "Uploading the audio…" : (STAGES[data?.status ?? "uploaded"] ?? "Processing…")}
        </p>
      ) : null}

      {r.phase === "ready" && data ? (
        <div className="flex flex-col gap-2">
          {data.ai_disposition ? (
            <div className="flex flex-wrap items-center gap-2">
              <Sparkles aria-hidden className="size-4 text-accent" />
              <span className="text-fg">
                AI suggests <strong>{labelOf(dispositions, data.ai_disposition)}</strong>
              </span>
              {data.ai_confidence !== null ? <Tag>{Math.round(data.ai_confidence * 100)}% sure</Tag> : null}
              <Button size="sm" variant="ghost" onClick={() => onUseSuggestion(data.ai_disposition ?? "", data.ai_summary ?? "")}>
                Use it
              </Button>
            </div>
          ) : null}
          {data.ai_summary ? <p className="text-fg-muted">{data.ai_summary}</p> : null}
          <Transcript recording={data} />
          <Button size="sm" variant="ghost" className="self-start" onClick={r.reset}>
            <RotateCcw /> Record again
          </Button>
        </div>
      ) : null}

      {r.phase === "failed" ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-danger">{r.error ?? "The recording didn't go through."}</span>
          {r.recordingId ? (
            <Button size="sm" variant="ghost" onClick={() => void r.retry()}>
              <RefreshCw /> Retry transcription
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={r.reset}>
            <Mic /> Start a new recording
          </Button>
        </div>
      ) : null}

      {r.error && r.phase === "idle" ? <p className="mt-2 text-danger">{r.error}</p> : null}
    </section>
  );
}
