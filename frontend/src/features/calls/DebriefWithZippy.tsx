import type { Recording } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Button } from "@/shared/ui";
import { useZippy } from "@/features/zippy/context";
import { ZippyMark } from "@/features/zippy/ZippyMark";

/** Zippy reads the call's transcript against the team's qualification bar and proposes the updates, a follow-up and coaching notes. */
export function DebriefWithZippy({ recording, who }: { recording: Recording; who: string | null }) {
  const zippy = useZippy();
  if (recording.status !== "ready" || !recording.transcript) return null;
  const label = `Call${who ? ` with ${who}` : ""}, ${formatDateTime(recording.created_at)}`;
  return (
    <Button
      size="sm"
      variant="ghost"
      disabled={zippy.busy}
      onClick={() => zippy.ask({ playbook: "call_debrief", label: "Debrief this call", shown: "Debrief this call.", page: { type: "call", id: recording.id, label }, fresh: true })}
    >
      <ZippyMark className="size-4" /> Debrief with Zippy
    </Button>
  );
}
