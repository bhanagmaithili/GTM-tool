import { Copy } from "lucide-react";

import { Cites } from "@/features/research/Citations";
import type { MeetingPrepBrief, ResearchSource } from "@/shared/api/generated/model";
import { humanize } from "@/shared/lib/format";
import { Tag, toast } from "@/shared/ui";

type Sources = Map<number, ResearchSource>;

function Part({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="flex items-center justify-between gap-2 text-xs font-medium text-fg-muted">
        {title}
        {action}
      </h3>
      {children}
    </section>
  );
}

const MEDDPICC: Record<string, string> = {
  metrics: "Metrics", economic_buyer: "Economic buyer", decision_criteria: "Decision criteria", decision_process: "Decision process",
  paper_process: "Paper process", identify_pain: "Pain", champion: "Champion", competition: "Competition",
};  // prettier-ignore

/** The plan for the room: agenda, discovery and MEDDPICC gaps, the talk track and demo, objections, competition, proof, success. */
export function MeetingPrepDetail({ brief, sources }: { brief: MeetingPrepBrief; sources: Sources }) {
  return (
    <div className="flex flex-col gap-4">
      {brief.agenda.length ? (
        <Part
          title="Agenda"
          action={
            brief.agenda_to_send ? (
              <button
                type="button"
                className="inline-flex items-center gap-1 hover:text-fg"
                onClick={() => void navigator.clipboard.writeText(brief.agenda_to_send).then(() => toast.success("Agenda copied, ready to send"))}
              >
                <Copy className="size-3" /> Copy the one to send them
              </button>
            ) : null
          }
        >
          <ol className="flex flex-col gap-1 text-sm">
            {brief.agenda.map((item, index) => (
              <li key={index} className="flex gap-2">
                <span className="w-12 shrink-0 text-right text-fg-subtle tabular-nums">{item.minutes} min</span>
                <span className="text-fg">{item.item}</span>
              </li>
            ))}
          </ol>
        </Part>
      ) : null}

      {brief.gaps.length ? (
        <Part title="MEDDPICC: what we know, what to ask today">
          <ul className="flex flex-col gap-1.5 text-sm">
            {brief.gaps.map((gap) => (
              <li key={gap.dimension} className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-2">
                <span className="text-fg-muted">{MEDDPICC[gap.dimension] ?? humanize(gap.dimension)}</span>
                <span>
                  {gap.known ? (
                    <span className="text-fg">
                      {gap.known}
                      <Cites cites={gap.cites} sources={sources} />
                    </span>
                  ) : (
                    <span className="text-warning">Unknown.</span>
                  )}
                  {gap.ask ? <span className="block text-fg-muted">Ask: {gap.ask}</span> : null}
                </span>
              </li>
            ))}
          </ul>
        </Part>
      ) : null}

      {brief.discovery.length ? (
        <Part title={`Discovery (${brief.discovery.length} questions)`}>
          <ol className="flex list-decimal flex-col gap-1 pl-5 text-sm text-fg marker:text-fg-subtle">
            {brief.discovery.map((item) => (
              <li key={item.question}>
                {item.question} <span className="text-xs text-fg-subtle">· {MEDDPICC[item.meddpicc] ?? humanize(item.meddpicc)}</span>
              </li>
            ))}
          </ol>
        </Part>
      ) : null}

      {brief.talk_track || brief.demo.length ? (
        <Part title="Talk track and demo">
          {brief.talk_track ? <p className="rounded-md border-l-2 border-accent bg-surface-raised px-3 py-2 text-sm text-fg">{brief.talk_track}</p> : null}
          {brief.demo.map((stop, index) => (
            <div key={index} className="text-sm">
              <p className="font-medium text-fg">
                {index + 1}. {stop.show}
              </p>
              <p className="text-fg-muted">
                For: {stop.pain} · End on: {stop.question}
              </p>
            </div>
          ))}
        </Part>
      ) : null}

      {brief.objections.length ? (
        <Part title="If they say">
          {brief.objections.map((objection) => (
            <div key={objection.they_say} className="text-sm">
              <p className="font-medium text-fg">“{objection.they_say}”</p>
              <p className="text-fg-muted">
                {objection.respond}
                {objection.then_ask ? <span className="text-fg"> {objection.then_ask}</span> : null}
                <Cites cites={objection.cites} sources={sources} />
              </p>
            </div>
          ))}
        </Part>
      ) : null}

      {brief.competition.map((card, index) => (
        <div key={index} className="flex flex-col gap-1 rounded-lg border border-line px-3 py-2.5 text-sm">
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

      {brief.proof.length ? (
        <Part title="Proof to use">
          <ul className="flex flex-col gap-1 text-sm">
            {brief.proof.map((proof) => (
              <li key={proof.customer}>
                <span className="font-medium text-fg">{proof.customer}:</span> <span className="text-fg">{proof.result}</span>
                <Cites cites={proof.cites} sources={sources} />
              </li>
            ))}
          </ul>
        </Part>
      ) : null}

      {brief.success.length ? (
        <Part title="It went well if">
          <ul className="flex flex-col gap-1 text-sm">
            {brief.success.map((item) => (
              <li key={item} className="flex items-start gap-2 text-fg">
                <Tag color="green">✓</Tag>
                <span className="min-w-0 flex-1">{item}</span>
              </li>
            ))}
          </ul>
        </Part>
      ) : null}
    </div>
  );
}
