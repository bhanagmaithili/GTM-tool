import { Mic, Square, Trash2 } from "lucide-react";

import { Button } from "@/shared/ui";
import type { VoiceNote } from "./useVoiceNote";

function clock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

/** Record, stop, or throw a take away. The words are written out on the server, and the recording is kept beside them. */
export function VoiceCapture({ voice }: { voice: VoiceNote }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
      {voice.recording ? (
        <>
          <Button size="sm" onClick={() => void voice.stop()}>
            <Square aria-hidden className="size-3.5" /> Stop
          </Button>
          <span role="status" className="tabular-nums text-danger">
            Recording {clock(voice.elapsed)}
          </span>
        </>
      ) : voice.note ? (
        <>
          <span role="status" className="tabular-nums text-fg">
            Recorded {clock(voice.elapsed)}
          </span>
          <Button size="sm" variant="ghost" onClick={voice.clear}>
            <Trash2 aria-hidden className="size-3.5" /> Discard
          </Button>
        </>
      ) : (
        <Button size="sm" variant="ghost" onClick={() => void voice.start()}>
          <Mic aria-hidden className="size-3.5" /> Record instead
        </Button>
      )}
      {voice.error ? <span className="basis-full text-danger">{voice.error}</span> : null}
    </div>
  );
}
