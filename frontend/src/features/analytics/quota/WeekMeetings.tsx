import { CalendarCheck } from "lucide-react";

import type {
  WeeklyLine,
  WeeklyPod,
  WeeklyTeam,
} from "@/shared/api/generated/model";
import { FigureLink } from "@/features/plan/FigureLink";
import { meetingsLink } from "@/features/plan/planFilter";
import { Card, CardBody, CardHeader, Tag } from "@/shared/ui";

const link = (line: WeeklyLine) =>
  meetingsLink(line.list_kind, line.person.id, "week", line.week_start);
const what = (line: WeeklyLine) =>
  line.plan_role === "ae"
    ? "qualified meetings"
    : "qualified meetings you sourced";
const left = (line: WeeklyLine) =>
  line.days_left > 0
    ? `${line.days_left} day${line.days_left === 1 ? "" : "s"} left`
    : "week over";

/** This week's qualified meetings against the plan's weekly target (the monthly target over four, rounded up). */
export function WeekStrip({ line, name }: { line: WeeklyLine; name?: string }) {
  return (
    <Card aria-label="This week" data-tour="quota-week">
      <CardBody className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="flex items-center gap-2 text-fg">
          <CalendarCheck aria-hidden className="size-4 text-fg-muted" />
          <span className="font-medium">
            {name ? `${name}, ${line.week_label}` : line.week_label}
          </span>
        </span>
        <span className="tabular-nums text-fg">
          <FigureLink to={link(line)} count={line.count}>
            {line.count} of {line.target}
          </FigureLink>{" "}
          {what(line)}
        </span>
        <span className="flex items-center gap-2 text-fg-muted">
          {line.met ? (
            <Tag color="green">Target met</Tag>
          ) : (
            <span>{line.remaining} to go</span>
          )}
          <span>{left(line)}</span>
        </span>
      </CardBody>
    </Card>
  );
}

function Pod({ pod }: { pod: WeeklyPod }) {
  return (
    <div className="flex flex-col gap-1" aria-label={pod.label}>
      <p className="flex items-center justify-between text-sm font-medium text-fg">
        <span>{pod.label}</span>
        <span className="tabular-nums text-fg-muted">
          {`${pod.count} of ${pod.target} (AEs)`}
        </span>
      </p>
      <ul className="divide-y divide-line text-sm">
        {pod.lines.map((line) => (
          <li
            key={line.person.id}
            className="flex items-center justify-between gap-2 py-1.5"
          >
            <span className="text-fg">
              {line.person.name}{" "}
              <span className="text-xs text-fg-muted">
                {line.plan_role === "ae" ? "AE" : "SDR"}
              </span>
            </span>
            <span className="tabular-nums text-fg-muted">
              <FigureLink to={link(line)} count={line.count}>
                {line.count} of {line.target}
              </FigureLink>
              {line.met ? " ✓" : ""}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The whole team's week by pod, for the Head of Sales and admins. An SDR's meeting is listed on their line; the pod total is the AEs' (the AE delivers). */
export function TeamWeek({ team }: { team: WeeklyTeam }) {
  return (
    <Card aria-label="Team this week" data-tour="quota-week">
      <CardHeader
        title={`${team.week_label}: qualified meetings`}
        actions={
          <span className="text-sm font-normal tabular-nums text-fg-muted">{`${team.count} of ${team.target} across the AEs`}</span>
        }
      />
      <CardBody className="flex flex-col gap-4">
        {team.pods.length ? (
          team.pods.map((pod) => <Pod key={pod.key} pod={pod} />)
        ) : (
          <p className="text-sm text-fg-muted">
            Nobody is on the sales plan yet.
          </p>
        )}
      </CardBody>
    </Card>
  );
}
