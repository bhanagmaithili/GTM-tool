import { Check, Mail } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { DealDetail, DealOptions, EngagementSignal } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDate, formatDateTime, formatDay, formatRelative, humanize } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { labelOf } from "@/shared/lib/picklists";
import { Avatar, Button, InlineEdit, Tag, Tooltip } from "@/shared/ui";
import { engagementTone } from "./dealSignals";
import type { SaveDeal } from "./useDealPatch";

function Highlight({ label, children, hint, tone }: { label: string; children: ReactNode; hint?: string; tone?: "danger" | "warning" }) {
  return (
    <div className="rounded-lg border border-line px-3.5 py-3">
      <span className="text-xs text-fg-muted">{label}</span>
      <span className={cn("mt-1 block truncate text-lg font-semibold tracking-tight tabular-nums", tone === "danger" ? "text-danger" : tone === "warning" ? "text-warning" : "text-fg")}>
        {children}
      </span>
      {hint ? <span className="mt-0.5 block truncate text-xs text-fg-subtle">{hint}</span> : null}
    </div>
  );
}

function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section>
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <h3 className="text-xs font-medium text-fg-muted">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function Engagement({ side, signal, now }: { side: string; signal: EngagementSignal | null; now: Date }) {
  const tone = engagementTone(signal, now);
  return (
    <div className="rounded-lg border border-line px-3.5 py-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-fg-muted">{side}</span>
        <Tag color={tone.color} dot>
          {tone.label}
        </Tag>
      </div>
      {signal ? (
        <>
          <p className="mt-1.5 truncate font-medium text-fg">{signal.label}</p>
          {signal.detail ? <p className="mt-0.5 line-clamp-2 text-fg-muted">{signal.detail}</p> : null}
          <p className="mt-1 text-xs text-fg-subtle">
            {formatRelative(signal.at, now)}
            {signal.reason ? ` · ${signal.reason}` : ""}
          </p>
        </>
      ) : (
        <p className="mt-1.5 text-fg-subtle">No touch captured yet</p>
      )}
    </div>
  );
}

function duration(from: string, to: string | null, now: Date): string {
  const ms = (to ? new Date(to) : now).getTime() - new Date(from).getTime();
  const minutes = Math.max(0, Math.round(ms / 60_000));
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)}h`;
  return `${Math.round(minutes / 1440)}d`;
}

interface Props {
  deal: DealDetail;
  options: DealOptions | undefined;
  canEdit: boolean;
  now: Date;
  save: SaveDeal;
}

/** The next move first, then who's engaged, the deal's story, its people and its path so far. */
export function DealOverview({ deal, options, canEdit, now, save }: Props) {
  const due = deal.next_step_due_at ? new Date(deal.next_step_due_at) : null;
  const overdue = Boolean(due && due < now);
  return (
    <div className="flex flex-col gap-6 py-5">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
        <Highlight label="Value" hint={deal.currency}>
          {money(deal.value, deal.currency)}
        </Highlight>
        <Highlight label="In this stage" hint={deal.stall_threshold_days ? `Stalls after ${deal.stall_threshold_days} business days` : "No stall limit"} tone={deal.stalled ? "warning" : undefined}>
          {deal.days_in_stage}d
        </Highlight>
        <Highlight label="Date of meeting" hint={deal.close_date ? `Close date ${formatDay(deal.close_date)}` : "No close date yet"}>
          {deal.close_date_est ? formatDay(deal.close_date_est) : "—"}
        </Highlight>
        <Highlight label="MEDDPICC" hint={`${deal.meddpicc.green} green · ${deal.meddpicc.yellow} yellow · ${deal.meddpicc.red} red`}>
          {deal.meddpicc.score === null ? "—" : `${deal.meddpicc.score}%`}
        </Highlight>
      </div>

      <Section title="Next step">
        <div className={cn("rounded-lg border px-3.5 py-3", overdue ? "border-danger bg-danger-soft" : "border-line")}>
          <InlineEdit kind="textarea" label="Next step" emptyLabel="Add a next step…" value={deal.next_step} readOnly={!canEdit} onSave={(value) => save({ next_step: value })} />
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            {due && !canEdit ? <Tag color={overdue ? "red" : "blue"}>{overdue ? "Overdue" : "Due"} {formatDateTime(due)}</Tag> : null}
            {canEdit ? <span className={overdue ? "font-medium text-danger" : undefined}>{overdue ? "Overdue since" : "Due"}</span> : null}
            {canEdit ? (
              <input
                type="datetime-local"
                aria-label="Next step due"
                className="h-7 rounded-md border border-line bg-surface px-2 text-xs text-fg"
                defaultValue={due ? new Date(due.getTime() - due.getTimezoneOffset() * 60_000).toISOString().slice(0, 16) : ""}
                key={deal.next_step_due_at ?? "none"}
                onBlur={(event) => {
                  const next = event.target.value ? new Date(event.target.value).toISOString() : null;
                  if (next !== (deal.next_step_due_at ?? null)) void save({ next_step_due_at: next });
                }}
              />
            ) : null}
            <span>{deal.owner ? `Beacon reminds ${deal.owner.name} when it's due.` : "Assign an AE to get a reminder."}</span>
            {canEdit && deal.next_step ? (
              <Button size="xs" className="ml-auto" onClick={() => void save({ next_step: null, next_step_due_at: null })}>
                <Check /> Done
              </Button>
            ) : null}
          </div>
        </div>
      </Section>

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        <Engagement side="Rep" signal={deal.seller} now={now} />
        <Engagement side="Client" signal={deal.client} now={now} />
      </div>

      {deal.close_reason ? (
        <div className="rounded-lg border border-line bg-surface-raised px-3.5 py-2.5 text-sm">
          <span className="text-fg-muted">Close reason: </span>
          <span className="font-medium text-fg">{labelOf(options?.close_reasons, deal.close_reason)}</span>
          {deal.close_reason_detail ? <span className="text-fg"> · {deal.close_reason_detail}</span> : null}
        </div>
      ) : null}

      <Section title="Qualification criteria">
        <InlineEdit kind="textarea" label="Qualification criteria" emptyLabel="What makes this a real opportunity: required once the demo is done" value={deal.qualification_reason} readOnly={!canEdit} onSave={(value) => save({ qualification_reason: value })} />
      </Section>
      <Section title="Description">
        <InlineEdit kind="textarea" label="Description" emptyLabel="Add what the deal is about" value={deal.description} readOnly={!canEdit} onSave={(value) => save({ description: value })} />
      </Section>

      <Section title={`Stakeholders · ${deal.stakeholders.length}`}>
        {deal.stakeholders.length ? (
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {deal.stakeholders.map((person) => (
              <li key={person.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <Avatar name={person.name} />
                <span className="min-w-0 flex-1">
                  <Link to={`/prospects/${person.id}`} className="block truncate font-medium text-fg hover:underline">
                    {person.name}
                  </Link>
                  <span className="block truncate text-xs text-fg-muted">{[person.title, person.role ? humanize(person.role) : null].filter(Boolean).join(" · ") || "—"}</span>
                </span>
                {person.persona && person.persona !== "unknown" ? <Tag>{humanize(person.persona)}</Tag> : null}
                {person.email ? (
                  <Tooltip content={`Email ${person.email}`}>
                    <a href={`mailto:${person.email}`} aria-label={`Email ${person.name}`} className="rounded p-1 text-fg-muted hover:bg-surface-overlay hover:text-fg">
                      <Mail className="size-3.5" />
                    </a>
                  </Tooltip>
                ) : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-subtle">No one is linked yet. People the meeting was booked with are linked automatically.</p>
        )}
      </Section>

      <Section title="Stage journey">
        <ol className="flex flex-col gap-1.5 text-sm">
          {deal.journey.map((visit, index) => (
            <li key={`${visit.stage}-${visit.entered_at}`} className="flex flex-wrap items-baseline gap-x-2">
              <span className={cn("w-12 shrink-0 text-xs tabular-nums", visit.left_at ? "text-fg-subtle" : "font-medium text-accent")}>{duration(visit.entered_at, visit.left_at, now)}</span>
              <span className={visit.left_at ? "text-fg-muted" : "font-medium text-fg"}>{visit.label}</span>
              {!visit.left_at ? <Tag color="blue">Now</Tag> : null}
              <span className="text-xs text-fg-subtle">
                {formatDate(visit.entered_at)}
                {visit.by ? ` · ${visit.by.name}` : index === 0 ? " · created" : ""}
                {visit.reason ? ` · ${labelOf(options?.close_reasons, visit.reason)}` : ""}
              </span>
            </li>
          ))}
        </ol>
      </Section>
    </div>
  );
}
