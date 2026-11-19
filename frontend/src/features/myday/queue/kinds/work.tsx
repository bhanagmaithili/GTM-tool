import { CircleCheck, Linkedin, Mail, MessageCircle, Phone } from "lucide-react";
import type { ReactNode } from "react";

import { ReEnrichOne } from "@/features/calls/NoNumber";
import { LocalTime } from "@/features/prospects/ProspectCells";
import { linkedinOutcome } from "@/features/sequences/stepOutcome";
import { DoIt } from "@/features/tasks/DoIt";
import { actionHref, CAMPAIGN_ACTIONS, dueLabel, recordHref } from "@/features/tasks/taskDue";
import type { TaskItem } from "@/shared/api/generated/model";
import { Button, MenuItem, Tooltip } from "@/shared/ui";
import type { ItemOf } from "../types";
import { otherParts } from "./others";
import { dealHref, dueFrom } from "./rowText";
import { MenuLink, PrimaryLink, snoozeChoices, type Ink, type RowContext, type RowParts } from "./shared";

const dueOf = (at: string | null | undefined, overdue: boolean, now: Date) => (at ? { label: dueFrom(dueLabel(at, now)), late: overdue } : undefined);

interface Reachable {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
  linkedin_url: string | null;
  sequence_status: string | null;
  linkedin_status: string | null;
}

/** The way to reach them: a call when there's a number, else an email, else LinkedIn. */
function reach(person: Reachable, ink: Ink, ctx: RowContext): ReactNode {
  if (person.phone) {
    return (
      <Button size="sm" variant={ink} onClick={() => ctx.call({ prospectId: person.id, name: person.name, phone: person.phone })}>
        <Phone /> Call
      </Button>
    );
  }
  if (person.email || person.linkedin_url) {
    const channel = person.email ? "email" : "linkedin";
    return (
      <Tooltip content="No phone number on file">
        <Button size="sm" variant={ink} onClick={() => ctx.touch(channel, person)}>
          {person.email ? <Mail /> : <Linkedin />} {person.email ? "Email" : "LinkedIn"}
        </Button>
      </Tooltip>
    );
  }
  return (
    <Tooltip content="No phone, email or LinkedIn on file">
      <span>
        <Button size="sm" variant={ink} disabled>
          <Phone /> Call
        </Button>
      </span>
    </Tooltip>
  );
}

function snoozeItems(task: TaskItem, ctx: RowContext): ReactNode {
  return snoozeChoices(ctx, (until) => void ctx.actions.reschedule(task.id, until, task.due_at));
}

/** A task's Snooze. On a day you can only read, the server says nothing can be managed, and the button still shows, greyed like the rest. */
const taskSnooze = (task: TaskItem, ctx: RowContext) => (task.can_manage || !ctx.canAct ? snoozeItems(task, ctx) : undefined);

function callbackParts(item: ItemOf<"callback">, ctx: RowContext): RowParts {
  const followUp = item.source;
  const person = followUp.prospect;
  const company = person.account?.name;
  return {
    kind: "callback",
    mark: <Phone />,
    title: `Call ${person.name}${company ? ` · ${company}` : ""}`,
    href: `/prospects/${person.id}`,
    subtitle: (
      <>
        {[person.title, followUp.note ? `Last time: ${followUp.note}` : null].filter(Boolean).join(" · ")}
        {person.timezone ? (
          <span className="ml-1.5">
            <LocalTime timezone={person.timezone} source={person.timezone_source} now={ctx.now} />
          </span>
        ) : null}
      </>
    ),
    tag: { label: "Callback", color: "gray" },
    due: dueOf(followUp.due_at, item.overdue, ctx.now),
    primary: (ink) => reach(person, ink, ctx),
    snooze: snoozeChoices(ctx, (until) => ctx.moveFollowUp(followUp, until), "Follow up"),
    menu: <MenuItem onSelect={() => ctx.moveFollowUp(followUp, null)}>No follow-up needed</MenuItem>,
    label: `Call ${person.name}${company ? ` at ${company}` : ""}`,
  };
}

const STEP_NAMES: Record<string, string> = { call: "Call", email: "Email", linkedin: "LinkedIn", whatsapp: "WhatsApp", task: "Task" };
const STEP_MARKS: Record<string, ReactNode> = { call: <Phone />, email: <Mail />, linkedin: <Linkedin />, whatsapp: <MessageCircle />, task: <CircleCheck /> };

function stepPrimary(task: TaskItem, ink: Ink, ctx: RowContext): ReactNode {
  const step = task.step;
  const person = task.prospect;
  if (step?.type === "task") {
    return (
      <Button size="sm" variant={ink} onClick={() => ctx.completeStep(task.id)}>
        Mark done
      </Button>
    );
  }
  // An email is read and sent in its own window, where the whole of it shows.
  if (step?.type === "email") {
    return (
      <Button size="sm" variant={ink} onClick={() => ctx.openReview(task)}>
        <Mail /> Review
      </Button>
    );
  }
  if (!person || !step) return null;
  if (step.type === "call" && !person.phone) return <ReEnrichOne prospectId={person.id} variant={ink} />;
  if (step.type === "call") {
    return (
      <Button size="sm" variant={ink} onClick={() => ctx.call({ prospectId: person.id, name: person.name, phone: person.phone ?? null, cadenceTaskId: task.id })}>
        <Phone /> Call
      </Button>
    );
  }
  if (step.type === "linkedin" || step.type === "whatsapp") {
    return (
      <Button size="sm" variant={ink} onClick={() => ctx.touch(step.type as "linkedin" | "whatsapp", person, task.id, step.type === "linkedin" ? linkedinOutcome(step.linkedin_category) : undefined)}>
        {step.type === "linkedin" ? (
          <>
            <Linkedin /> LinkedIn
          </>
        ) : (
          "Log WhatsApp"
        )}
      </Button>
    );
  }
  return null;
}

function stepParts(item: ItemOf<"step">, ctx: RowContext): RowParts {
  const task = item.source;
  const type = task.step?.type ?? "task";
  const name = task.prospect?.name ?? task.title;
  return {
    kind: "step",
    mark: STEP_MARKS[type] ?? <CircleCheck />,
    title: `${STEP_NAMES[type] ?? "Step"} · ${name}`,
    href: task.prospect ? `/prospects/${task.prospect.id}` : undefined,
    subtitle: task.step ? `${task.step.sequence_name} · step ${task.step.number} of ${task.step.total}` : undefined,
    due: dueOf(task.due_at, item.overdue, ctx.now),
    primary: (ink) => stepPrimary(task, ink, ctx),
    snooze: taskSnooze(task, ctx),
    menu: <MenuItem onSelect={() => void ctx.actions.skip(task.id)}>Skip this step</MenuItem>,
    label: `${STEP_NAMES[type] ?? "Step"} for ${name}`,
  };
}

function commitmentParts(item: ItemOf<"commitment">, ctx: RowContext): RowParts {
  const task = item.source;
  return {
    kind: "commitment",
    mark: <CircleCheck />,
    title: `You said: ${task.title}`,
    href: task.record ? (task.record.type === "deal" ? dealHref(task.record.id) : recordHref(task.record)) : undefined,
    subtitle: task.record?.name,
    due: dueOf(task.due_at, item.overdue, ctx.now),
    primary: (ink) => (
      <Button size="sm" variant={ink} onClick={() => void ctx.actions.complete(task.id)}>
        Done
      </Button>
    ),
    snooze: taskSnooze(task, ctx),
    menu: task.record ? <MenuLink to={task.record.type === "deal" ? dealHref(task.record.id) : recordHref(task.record)}>Open deal</MenuLink> : undefined,
    label: `You said ${task.title}`,
  };
}

function taskPrimary(task: TaskItem, ink: Ink, ctx: RowContext): ReactNode {
  if (task.recommended_action === "follow_up_personally" && task.prospect) return reach(task.prospect, ink, ctx);
  const place = actionHref(task.recommended_action);
  if (place || (task.kind === "suggested" && task.recommended_action && CAMPAIGN_ACTIONS.has(task.recommended_action))) {
    return (
      <PrimaryLink to={place ?? "/review-send"} ink={ink}>
        Review
      </PrimaryLink>
    );
  }
  if (!task.can_manage) return null;
  if (task.kind === "suggested" && task.recommended_action) return <DoIt action={task.recommended_action} variant={ink} onAccept={() => void ctx.actions.accept(task.id)} />;
  return (
    <Button size="sm" variant={ink} onClick={() => void ctx.actions.complete(task.id)}>
      Done
    </Button>
  );
}

function taskParts(item: ItemOf<"task">, ctx: RowContext): RowParts {
  const task = item.source;
  return {
    kind: "task",
    mark: <CircleCheck />,
    title: task.title,
    href: task.record ? recordHref(task.record) : actionHref(task.recommended_action),
    subtitle: [task.record?.name, task.record?.subtitle].filter(Boolean).join(" · ") || undefined,
    due: dueOf(task.due_at, item.overdue, ctx.now),
    primary: (ink) => taskPrimary(task, ink, ctx),
    snooze: taskSnooze(task, ctx),
    menu: (
      <>
        <MenuItem onSelect={() => ctx.openTask(task)}>Open</MenuItem>
        {task.recommended_action === "follow_up_personally" && task.can_manage ? <MenuItem onSelect={() => void ctx.actions.complete(task.id)}>Mark done</MenuItem> : null}
      </>
    ),
    label: task.title,
  };
}

export function workParts(item: ItemOf<"callback" | "step" | "commitment" | "task" | "new_lead" | "update_asked" | "inbox">, ctx: RowContext): RowParts {
  if (item.kind === "callback") return callbackParts(item, ctx);
  if (item.kind === "step") return stepParts(item, ctx);
  if (item.kind === "commitment") return commitmentParts(item, ctx);
  if (item.kind === "task") return taskParts(item, ctx);
  return otherParts(item, ctx);
}
