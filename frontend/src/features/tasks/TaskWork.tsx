import { CallScreen } from "@/features/calls/CallScreen";
import { LogTouchDialog } from "@/features/sequences/LogTouchDialog";
import type { TaskWork as Work } from "./useTaskWork";

/** The call screen and touch logger a task opens; one of each per page. */
export function TaskWork({ work, next, onAdvance }: { work: Work; next?: { id: string; name: string } | null; onAdvance?: (prospectId: string) => void }) {
  return (
    <>
      <CallScreen target={work.call} onClose={() => work.setCall(null)} next={next} onAdvance={onAdvance} />
      {work.touch ? (
        <LogTouchDialog
          key={`${work.touch.channel}:${work.touch.prospect.id}:${work.touch.taskId ?? ""}`}
          channel={work.touch.channel}
          prospect={work.touch.prospect}
          cadenceTaskId={work.touch.taskId}
          initial={work.touch.initial}
          onClose={() => work.setTouch(null)}
        />
      ) : null}
    </>
  );
}
