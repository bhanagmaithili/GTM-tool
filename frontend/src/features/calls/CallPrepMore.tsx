import { Copy } from "lucide-react";

import { Cites, Points } from "@/features/research/Citations";
import type { CallLastTime, CallPrepBrief, ResearchSource } from "@/shared/api/generated/model";
import { Tag, toast, type TagColor } from "@/shared/ui";

type Sources = Map<number, ResearchSource>;

const STATUS: Record<string, [string, TagColor]> = { done: ["Done", "green"], open: ["Open", "gray"], overdue: ["Overdue", "red"] };

function Heading({ children }: { children: string }) {
  return <h4 className="text-xs font-medium text-fg-muted">{children}</h4>;
}

/** Where the last conversation left off: what they said, who promised what, what's still open and what's changed. */
export function LastTime({ last, sources }: { last: CallLastTime; sources: Sources }) {
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-accent/30 bg-accent/5 px-3 py-2.5">
      <p className="text-xs font-medium text-accent">Where we left off · {last.when}</p>
      {last.their_words.length ? (
        <ul className="flex flex-col gap-1">
          {last.their_words.map((claim, index) => (
            <li key={index} className="text-fg">
              “{claim.text}”
              <Cites cites={claim.cites} sources={sources} />
            </li>
          ))}
        </ul>
      ) : null}
      {last.commitments.length ? (
        <ul className="flex flex-col gap-1">
          {last.commitments.map((item, index) => {
            const [label, color] = STATUS[item.status] ?? STATUS.open;
            return (
              <li key={index} className="flex items-start gap-1.5">
                <Tag color={color}>{label}</Tag>
                <span className="min-w-0 flex-1 text-fg">
                  <span className="text-fg-muted">{item.who === "us" ? "We: " : "They: "}</span>
                  {item.what}
                  <Cites cites={item.cites} sources={sources} />
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
      {last.open_loops.length ? (
        <div>
          <Heading>Still open</Heading>
          <ul className="list-disc pl-4 text-fg marker:text-fg-subtle">
            {last.open_loops.map((loop) => (
              <li key={loop}>{loop}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div>
        <Heading>Since then</Heading>
        <Points claims={last.changed} sources={sources} empty="Nothing new." />
      </div>
    </section>
  );
}

/** Talking points, battle cards and the voicemail: for when they want more than the opener. */
export function More({ brief, sources }: { brief: CallPrepBrief; sources: Sources }) {
  return (
    <div className="flex flex-col gap-3 border-t border-line-subtle pt-3">
      {brief.talking_points.length ? (
        <div className="flex flex-col gap-1.5">
          <Heading>Talking points</Heading>
          {brief.talking_points.map((point, index) => (
            <div key={index}>
              <p className="text-fg">
                {point.point}
                <Cites cites={point.cites} sources={sources} />
              </p>
              {point.proof ? <p className="text-fg-muted">Proof: {point.proof}</p> : null}
            </div>
          ))}
        </div>
      ) : null}
      {brief.battle_cards.map((card, index) => (
        <div key={index} className="flex flex-col gap-1 rounded-lg border border-line px-3 py-2.5">
          <p className="text-xs font-medium text-fg-muted">
            Battle card · {card.against}
            <Cites cites={card.cites} sources={sources} />
          </p>
          {card.evidence ? <p className="text-fg-muted">{card.evidence}</p> : null}
          <p className="text-fg">
            <span className="font-medium">Quick dismiss:</span> {card.quick_dismiss}
          </p>
          {card.landmines.length ? (
            <ul className="list-disc pl-4 text-fg marker:text-fg-subtle">
              {card.landmines.map((question) => (
                <li key={question}>{question}</li>
              ))}
            </ul>
          ) : null}
          {card.proof ? <p className="text-fg-muted">Proof: {card.proof}</p> : null}
        </div>
      ))}
      {brief.voicemail ? (
        <div>
          <h4 className="flex items-center justify-between text-xs font-medium text-fg-muted">
            Voicemail
            <button
              type="button"
              aria-label="Copy the voicemail"
              className="inline-flex items-center gap-1 hover:text-fg"
              onClick={() => void navigator.clipboard.writeText(brief.voicemail).then(() => toast.success("Voicemail copied"))}
            >
              <Copy className="size-3" /> Copy
            </button>
          </h4>
          <p className="text-fg-muted">{brief.voicemail}</p>
        </div>
      ) : null}
    </div>
  );
}
