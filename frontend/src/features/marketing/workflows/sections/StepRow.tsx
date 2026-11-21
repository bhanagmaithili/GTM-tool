import { ArrowDown, ArrowUp, ChevronDown, Trash2 } from "lucide-react";
import { useState } from "react";

import type { ChannelTemplateOptions, PersonRef, TemplateStep } from "@/shared/api/generated/model";
import { Button, Input, Select, Switch } from "@/shared/ui";
import { NotActive } from "../NotActiveTag";
import { PeopleChips } from "./PeopleChips";

type Opt = { value: string; label: string };
const choices = (opts: Opt[], blank: string) => <><option value="">{blank}</option>{opts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</>;

/** One step of the channel's template with every field of the spec: use, kind, who, person, agent action and Studio agent, starts, due, send-back, rounds, resubmit, comment and who is told. Starts nothing. */
export function StepRow({ step, index, count, steps, people, options, locked, allowAgent = true, onChange, onMove, onRemove }: {
  allowAgent?: boolean; step: TemplateStep; index: number; count: number; steps: TemplateStep[]; people: PersonRef[]; options: ChannelTemplateOptions; locked: boolean;
  onChange: (patch: Partial<TemplateStep>) => void; onMove: (by: number) => void; onRemove: () => void;
}) {
  const [more, setMore] = useState(false);
  const n = index + 1;
  const approve = step.kind === "approve";
  const kinds = options.step_kinds.filter((k) => allowAgent || k.value !== "agent"); // a project's steps are all done by people
  const names = people.map((p) => ({ value: p.id, label: p.name }));
  const onKind = (kind: TemplateStep["kind"]) => onChange({ kind, ...(kind !== "approve" ? { approver_id: null, send_back_to: null, rounds: null, resubmitted: null, comment_required: null } : {}), ...(kind !== "agent" ? { studio_agent: null } : {}) });
  return (
    <li className={`rounded-md border border-line-subtle bg-surface p-2 ${step.enabled === false ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-5 text-xs text-fg-muted">{n}.</span>
        <Switch label={`Use step ${n}`} checked={step.enabled !== false} disabled={locked} onChange={(on) => onChange({ enabled: on })} />
        <Select aria-label={`Step ${n} kind`} className="w-auto min-w-44 max-w-full shrink-0" value={step.kind} disabled={locked} onChange={(e) => onKind(e.target.value as TemplateStep["kind"])}>{kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</Select>
        <Input aria-label={`Step ${n} label`} className="max-w-56" placeholder="Name of the step" value={step.label ?? ""} disabled={locked} onChange={(e) => onChange({ label: e.target.value || null })} />
        {locked ? null : (
          <span className="ml-auto flex gap-1">
            <Button variant="ghost" size="sm" aria-label={`Move step ${n} up`} disabled={index === 0} onClick={() => onMove(-1)}><ArrowUp className="size-3.5" /></Button>
            <Button variant="ghost" size="sm" aria-label={`Move step ${n} down`} disabled={index === count - 1} onClick={() => onMove(1)}><ArrowDown className="size-3.5" /></Button>
            <Button variant="ghost" size="sm" aria-label={`Remove step ${n}`} onClick={onRemove}><Trash2 className="size-3.5" /></Button>
          </span>
        )}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 pl-7 text-xs text-fg-muted">
        <Select aria-label={`Step ${n} person`} className="w-44" value={step.person_id ?? ""} disabled={locked} onChange={(e) => onChange({ person_id: e.target.value || null })}>{choices(names, "Person: owner")}</Select>
        {allowAgent && step.kind === "agent" ? (
          <span className="flex flex-col gap-0.5">
            <Select aria-label={`Step ${n} Studio agent`} className="w-52" value={step.studio_agent ?? ""} disabled={locked} onChange={(e) => onChange({ studio_agent: e.target.value || null })}><option value="">Choose an agent</option>
              {(options.agents?.length ? options.agents : options.studio_agents.map((a) => ({ ...a, selectable: true, reason: null }))).map((a) => <option key={a.value} value={a.value} disabled={!a.selectable}>{a.label}{a.selectable ? "" : ` (${a.reason ?? "not ready"})`}</option>)}
              {step.studio_agent && !(options.agents ?? []).some((a) => a.value === step.studio_agent) && !options.studio_agents.some((a) => a.value === step.studio_agent) ? <option value={step.studio_agent} disabled>{step.studio_agent} (Slot not set up)</option> : null}</Select>
            {!step.studio_agent && step.enabled !== false ? <span className="text-2xs text-danger">Required before drafting</span> : null}
          </span>
        ) : null}
        {approve ? <Select aria-label={`Step ${n} approver`} className="w-52" value={step.approver_id ?? ""} disabled={locked} onChange={(e) => onChange({ approver_id: e.target.value || null })}>{choices(names, "Approver: the channel's")}</Select> : null}
        <button type="button" aria-expanded={more} aria-label={`Step ${n} more`} className="ml-auto inline-flex items-center gap-1 text-fg-muted hover:text-fg" onClick={() => setMore(!more)}>More <ChevronDown className={`size-3.5 transition-transform ${more ? "rotate-180" : ""}`} /></button>
      </div>
      {more ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 pl-7 text-xs text-fg-muted">
          <NotActive><Select aria-label={`Step ${n} who does it`} className="w-48" value={step.who ?? ""} disabled={locked} onChange={(e) => onChange({ who: e.target.value || null })}>{choices(options.who, "Who: not set")}</Select></NotActive>
          {allowAgent ? <NotActive><Select aria-label={`Step ${n} what the agent does`} className="w-56" value={step.agent_action ?? ""} disabled={locked} onChange={(e) => onChange({ agent_action: e.target.value || null })}>{choices(options.agent_actions, "Agent does: not set")}</Select></NotActive> : null}
          <Select aria-label={`Step ${n} starts`} className="w-56" value={step.starts ?? ""} disabled={locked} onChange={(e) => onChange({ starts: e.target.value || null, ...(e.target.value !== "fixed" ? { start_days: null } : {}) })}>{choices(options.starts, "Starts: not set")}</Select>
          <Select aria-label={`Step ${n} due`} className="w-60" value={step.due ?? ""} disabled={locked} onChange={(e) => onChange({ due: e.target.value || null })}>{choices(options.dues, "Due: not set")}</Select>
          {step.starts === "fixed" ? <label className="flex items-center gap-1.5">Days before publish <Input aria-label={`Step ${n} start days before publish`} type="number" min={0} max={60} className="w-20" value={step.start_days ?? ""} disabled={locked} onChange={(e) => onChange({ start_days: e.target.value === "" ? null : Math.min(60, Math.max(0, Number(e.target.value) || 0)) })} /></label> : null}
          <label className="flex items-center gap-1.5">Day <Input aria-label={`Step ${n} days after the period starts`} type="number" min={0} max={365} className="w-20" value={step.offset_days ?? 0} disabled={locked} onChange={(e) => onChange({ offset_days: Math.min(365, Math.max(0, Number(e.target.value) || 0)) })} /></label>
          <NotActive><div className="flex items-center gap-1.5">Tell when done <PeopleChips label={`step ${n} tell when done`} people={names} value={step.tell_ids ?? []} onChange={(ids) => onChange({ tell_ids: ids })} disabled={locked} /></div></NotActive>
          {approve ? (
            <>
              <NotActive><Select aria-label={`Step ${n} send back to`} className="w-56" value={step.send_back_to ? String(step.send_back_to) : ""} disabled={locked || index === 0} onChange={(e) => onChange({ send_back_to: e.target.value ? Number(e.target.value) : null })}>
                <option value="">If sent back: not set</option>{steps.slice(0, index).map((x, i) => <option key={i} value={i + 1}>Back to {i + 1}. {x.label || x.kind}</option>)}
              </Select></NotActive>
              <NotActive><Select aria-label={`Step ${n} rounds allowed`} className="w-44" value={step.rounds ?? ""} disabled={locked} onChange={(e) => onChange({ rounds: e.target.value || null })}>{choices(options.rounds, "Rounds: not set")}</Select></NotActive>
              <NotActive><Select aria-label={`Step ${n} when resubmitted`} className="w-72" value={step.resubmitted ?? ""} disabled={locked} onChange={(e) => onChange({ resubmitted: e.target.value || null })}>{choices(options.resubmits, "When resubmitted: not set")}</Select></NotActive>
              <NotActive><label className="flex items-center gap-1.5"><input type="checkbox" disabled={locked} checked={step.comment_required === true} onChange={(e) => onChange({ comment_required: e.target.checked })} /> Comment required when sent back</label></NotActive>
            </>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}
