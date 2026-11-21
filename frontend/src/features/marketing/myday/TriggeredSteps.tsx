import { Link } from "react-router-dom";

import { Button, Card, Tag } from "@/shared/ui";
import { useViewerZone } from "../review/useViewerZone";
import { triggeredButton, triggeredTarget, type TriggeredLine } from "./triggeredTypes";
import { useTriggeredSteps } from "./useTriggeredSteps";

const ATTENTION = "Needs attention"; // the agent's answer broke its contract: one line, Studio's reason in the sentence

function dueText(due: string | null): string {
  if (!due) return "No date";
  const [y, m, d] = due.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

export function TriggeredRow({ line }: { line: TriggeredLine }) {
  return (
    <li className="flex flex-col gap-2 px-4 py-2.5 text-sm sm:flex-row sm:items-center sm:gap-3">
      <span className="min-w-0 sm:flex-1">
        <span className="block font-medium">
          {line.title}
          {line.is_test ? (
            <Tag color="gray" className="ml-2">
              Test
            </Tag>
          ) : null}
        </span>
        {line.step === ATTENTION ? (
          <span className="block text-xs font-medium text-danger">
            {line.channel} · {line.sentence}
          </span>
        ) : (
          <span className="block text-xs text-fg-muted">
            {line.channel} · {line.step}
            {line.sentence ? ` · ${line.sentence}` : ""}
          </span>
        )}
      </span>
      <span className={line.state === "late" ? "text-xs font-medium text-danger" : "text-xs text-fg-muted"}>{dueText(line.due_on)}</span>
      <Button asChild size="sm" variant="secondary">
        <Link to={triggeredTarget(line)}>{triggeredButton[line.screen]}</Link>
      </Button>
    </li>
  );
}

/**
 * The triggered current step of each piece or slot that is on this person now, one line each, under the existing My day list.
 * Shows nothing at all (no heading, no gap) while there is nothing: with the new flow off on every channel the page is as before.
 */
export function TriggeredSteps() {
  const zone = useViewerZone();
  const { data } = useTriggeredSteps(zone);
  const lines = Array.isArray(data?.lines) ? data.lines : [];
  if (!lines.length) return null;
  return (
    <Card>
      <h2 className="border-b border-line-subtle px-4 py-2.5 text-sm font-medium">
        On you now <span className="tabular-nums text-fg-muted">{lines.length}</span>
      </h2>
      <ul className="divide-y divide-line-subtle">
        {lines.map((line) => (
          <TriggeredRow key={line.key} line={line} />
        ))}
      </ul>
    </Card>
  );
}
