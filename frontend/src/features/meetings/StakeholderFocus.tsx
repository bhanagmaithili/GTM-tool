import { Linkedin } from "lucide-react";

import { humanize } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { Block } from "./BriefSections";
import { coverage, plan, stakeholders } from "./research";

/** From the web-intel run: who to win over and how, the buying group covered, and the plan for the hour. */
export function StakeholderFocus({ research }: { research: Record<string, unknown> | null | undefined }) {
  const cards = stakeholders(research);
  const covered = coverage(research);
  const steps = plan(research);
  if (!cards.length && !covered && !steps.length) return null;
  return (
    <>
      {cards.length || covered ? (
        <Block title="Who to win over" hint={covered?.score !== null && covered?.score !== undefined ? `Buying group covered: ${Math.round(covered.score)}%` : undefined}>
          {covered && (covered.attending.length || covered.missing.length) ? (
            <div className="flex flex-wrap gap-1.5">
              {covered.attending.map((role) => (
                <Tag key={`a-${role}`} color="green">
                  {role}
                </Tag>
              ))}
              {covered.missing.map((role) => (
                <Tag key={`m-${role}`} color="amber">
                  Missing: {role}
                </Tag>
              ))}
            </div>
          ) : null}
          <div className="grid gap-2.5 md:grid-cols-2">
            {cards.map((card, index) => (
              <article key={`${card.name}-${index}`} className="rounded-lg border border-line p-3 text-sm">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium text-fg">{card.name}</span>
                  {card.persona ? <Tag color="blue">{humanize(card.persona)}</Tag> : null}
                  {card.status ? <Tag>{humanize(card.status)}</Tag> : null}
                  {card.linkedin ? (
                    <a href={card.linkedin} target="_blank" rel="noreferrer" aria-label={`${card.name} on LinkedIn`} className="ml-auto text-fg-subtle hover:text-fg">
                      <Linkedin className="size-3.5" />
                    </a>
                  ) : null}
                </div>
                {card.title ? <p className="text-xs text-fg-muted">{card.title}</p> : null}
                {card.focus ? (
                  <p className="mt-1.5">
                    <span className="font-medium">Cares about:</span> {card.focus}
                  </p>
                ) : null}
                {card.talkTrack ? (
                  <p className="mt-1">
                    <span className="font-medium">Talk track:</span> {card.talkTrack}
                  </p>
                ) : null}
                {card.questions.length ? (
                  <ul className="mt-1 ml-4 list-disc text-fg-muted">
                    {card.questions.map((question) => (
                      <li key={question}>{question}</li>
                    ))}
                  </ul>
                ) : null}
              </article>
            ))}
          </div>
        </Block>
      ) : null}
      {steps.length ? (
        <Block title="Plan for the meeting">
          <ol className="ml-5 list-decimal space-y-1 text-sm text-fg">
            {steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </Block>
      ) : null}
    </>
  );
}
