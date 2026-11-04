import { CallScreen } from "@/features/calls/CallScreen";
import { EmailDialog } from "@/features/reach/EmailDialog";
import { LinkedInDialog } from "@/features/reach/LinkedInDialog";
import { LogTouchDialog } from "@/features/sequences/LogTouchDialog";
import type { TaskWork as Work } from "./useTaskWork";

/** The call screen and the LinkedIn, email or WhatsApp window a task opens; one of each per page. */
export function TaskWork({ work, next, onAdvance }: { work: Work; next?: { id: string; name: string; label?: string } | null; onAdvance?: (prospectId: string) => void }) {
  return (
    <>
      <CallScreen target={work.call} onClose={() => work.setCall(null)} next={next} onAdvance={onAdvance} />
      {work.touch?.channel === "linkedin" ? (
        <LinkedInDialog
          key={`${work.touch.prospect.id}:${work.touch.taskId ?? ""}`}
          target={{ prospectId: work.touch.prospect.id, name: work.touch.prospect.name, taskId: work.touch.taskId, initial: work.touch.initial }}
          onClose={() => work.setTouch(null)}
        />
      ) : work.touch?.channel === "email" ? (
        <EmailDialog key={work.touch.prospect.id} target={{ prospectId: work.touch.prospect.id, name: work.touch.prospect.name, to: work.touch.prospect.email }} onClose={() => work.setTouch(null)} />
      ) : work.touch ? (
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
