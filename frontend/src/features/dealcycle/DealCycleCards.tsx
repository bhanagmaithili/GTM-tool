import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { changeDealCommitment, confirmDealLossReview, decideDealQualified, decideDealUpdate } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { DealCycleView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, Field, Select, Textarea, toast } from "@/shared/ui";
import { KeptByEmail } from "./EmailProof";

/** What an agent writes can be a list or an object, or a list of either. */
function readable(value: unknown): string {
  if (Array.isArray(value)) return value.map(readable).filter(Boolean).join("; ");
  if (value && typeof value === "object") return Object.entries(value).map(([key, item]) => `${key.replace(/_/g, " ")}: ${readable(item)}`).join("; ");
  return value === null || value === undefined ? "" : String(value);
}

/** A card's heading, with a line under it and room for a button. */
export function Head({ title, description, actions }: { title: ReactNode; description?: string; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-subtle px-4 py-2.5">
      <div className="min-w-0 flex-1 basis-48">
        <h2 className="text-sm font-medium text-fg">{title}</h2>
        {description ? <p className="break-words text-xs text-fg-muted">{description}</p> : null}
      </div>
      {actions}
    </div>
  );
}

async function attempt(work: () => Promise<unknown>, done: string, onDone: () => void): Promise<void> {
  try {
    await work();
    toast.success(done);
    onDone();
  } catch (error) {
    toast.error(isApiError(error) ? error.message : "That didn't save");
  }
}

const FIELD_WORDS: Record<string, string> = { stage: "Stage", close_date: "Close date", amount: "Amount", next_step: "Next step", qualified: "Qualified" };

export function UpdatesCard({ view, onChanged }: { view: DealCycleView; onChanged: () => void }) {
  if (!view.suggested_updates.length) return null;
  return (
    <Card data-tour="deal-suggested">
      <Head title="Suggested updates" description="One click, and the deal's updated. Nothing changes until you accept." />
      <ul className="divide-y divide-line-subtle text-sm">
        {view.suggested_updates.map((update) => (
          <li key={update.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
            <span className="min-w-0 flex-1 basis-56 break-words">
              <span className="font-medium text-fg">
                {FIELD_WORDS[update.field] ?? update.field}: {String(update.value ?? "")}
              </span>
              {update.reason ? <span className="block text-xs text-fg-muted">{update.reason}</span> : null}
            </span>
            <span className="flex gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => void attempt(() => decideDealUpdate(view.deal_id, update.id, "dismiss"), "Dismissed", onChanged)}>
                Dismiss
              </Button>
              <Button size="sm" variant="primary" data-tour="suggested-accept" onClick={() => void attempt(() => decideDealUpdate(view.deal_id, update.id, "accept"), "Updated", onChanged)}>
                Accept
              </Button>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function CommitmentsCard({ view, onChanged }: { view: DealCycleView; onChanged: () => void }) {
  const open = view.commitments.filter((item) => item.status === "open");
  if (!open.length && !view.commitments.some((item) => item.done_by)) return null;
  return (
    <Card data-tour="deal-commitments">
      <Head title="Commitments" description="Ours become tasks. Theirs get a reminder draft on the day." />
      <ul className="divide-y divide-line-subtle text-sm">
        {open.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
            <span className="min-w-0 flex-1 basis-56">
              <span className="block break-words text-fg">{item.text}</span>
              <span className="flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
                {item.owner_side === "beacon" ? "Beacon" : "Prospect"}
                {item.owner ? `, ${item.owner}` : ""}
                {item.due_at ? `, by ${formatDate(item.due_at)}` : ""}
                {item.overdue ? <Badge tone="danger">Overdue</Badge> : null}
              </span>
            </span>
            <span className="flex gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => void attempt(() => changeDealCommitment(item.id, { status: "dropped" }), "Dropped", onChanged)}>
                Drop
              </Button>
              <Button size="sm" onClick={() => void attempt(() => changeDealCommitment(item.id, { status: "done" }), "Done", onChanged)}>
                Done
              </Button>
            </span>
          </li>
        ))}
      </ul>
      <KeptByEmail view={view} />
    </Card>
  );
}

/** Qualified or not, within five business days of the demo (spec 33.3). */
export function DecisionCard({ view, onChanged }: { view: DealCycleView; onChanged: () => void }) {
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const [stage, setStage] = useState("nurture");
  if (view.qualified_status !== "pending") return null;
  const late = view.qualified_due_at && new Date(view.qualified_due_at) < new Date();
  return (
    <Card data-tour="deal-qualified">
      <Head title="Qualified or not?" description={view.qualified_due_at ? `Decide by ${formatDate(view.qualified_due_at)}. The MEDDPICC tab has the must-haves.` : undefined} actions={late ? <Badge tone="danger">Overdue</Badge> : undefined} />
      <CardBody className="flex flex-col gap-3 text-sm">
        {declining ? (
          <>
            <Field label="Why isn't it qualified?">
              <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} />
            </Field>
            <Field label="Where it goes" hint="The intent agent keeps watching it either way.">
              <Select value={stage} onChange={(event) => setStage(event.target.value)}>
                <option value="nurture">Nurture</option>
                <option value="cold">Cold</option>
              </Select>
            </Field>
          </>
        ) : null}
        <span className="flex flex-wrap justify-end gap-2">
          {declining ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => setDeclining(false)}>
                Back
              </Button>
              <Button size="sm" variant="primary" disabled={reason.trim().length < 10} onClick={() => void attempt(() => decideDealQualified(view.deal_id, { qualified: false, reason, stage }), "Marked not qualified", onChanged)}>
                Mark not qualified
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" data-tour="qualified-no" onClick={() => setDeclining(true)}>
                Not qualified
              </Button>
              <Button size="sm" variant="primary" data-tour="qualified-yes" onClick={() => void attempt(() => decideDealQualified(view.deal_id, { qualified: true }), "Marked qualified", onChanged)}>
                Qualified
              </Button>
            </>
          )}
        </span>
      </CardBody>
    </Card>
  );
}

const REVIEW_BULLET = /^[-•]\s+/;
const REVIEW_LABEL = /^([A-Z][^:]{0,40}):\s*(.*)$/;

/** A review as a person reads it: bold labels and bullets, from "Label: text" and "- " lines. A rep's own wording shows as they wrote it. */
function LossReviewText({ text }: { text: string }) {
  const sections = text.split(/\n\s*\n/).map((section) => section.split("\n").map((line) => line.trim()).filter(Boolean)).filter((lines) => lines.length);
  return (
    <div className="flex flex-col gap-3 break-words text-sm text-fg">
      {sections.map((lines, index) => {
        const bullets = lines.filter((line) => REVIEW_BULLET.test(line));
        return (
          <div key={index} className="flex flex-col gap-1">
            {lines.filter((line) => !REVIEW_BULLET.test(line)).map((line, at) => {
              const found = REVIEW_LABEL.exec(line);
              return (
                <p key={at}>
                  {found ? <span className="font-medium">{found[1]}:</span> : line}
                  {found && found[2] ? ` ${found[2]}` : null}
                </p>
              );
            })}
            {bullets.length ? (
              <ul className="ml-4 flex list-disc flex-col gap-1 text-fg-muted">
                {bullets.map((line, at) => (
                  <li key={at}>{line.replace(REVIEW_BULLET, "")}</li>
                ))}
              </ul>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

/** A box as tall as what's in it, so there's nothing to scroll. */
function LossReviewEditor({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const box = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${element.scrollHeight + 2}px`;
  }, [value]);
  return <Textarea ref={box} aria-label="Loss review" autoFocus className="resize-none overflow-hidden" value={value} onChange={(event) => onChange(event.target.value)} />;
}

/** A short review of why it was lost, for the AE to confirm (spec 33.10). */
export function LossReviewCard({ view, onChanged }: { view: DealCycleView; onChanged: () => void }) {
  const [draft, setDraft] = useState(view.loss_review ?? "");
  const [editing, setEditing] = useState(false);
  if (!view.loss_review) return null;
  if (view.loss_review_confirmed_at) {
    return (
      <Card>
        <Head title="Loss review" description={`Confirmed ${formatRelative(view.loss_review_confirmed_at)}. The intent agent has it.`} />
        <CardBody>
          <LossReviewText text={view.loss_review} />
        </CardBody>
      </Card>
    );
  }
  return (
    <Card data-tour="deal-loss-review">
      <Head title="Loss review" description="Drafted from the deal's history. Confirm it, and the intent agent knows what would reopen this." />
      <CardBody className="flex flex-col gap-3">
        {editing ? <LossReviewEditor value={draft} onChange={setDraft} /> : <LossReviewText text={draft} />}
        <span className="flex justify-end gap-2">
          {editing ? (
            <Button
              size="sm"
              onClick={() => {
                setDraft(view.loss_review ?? "");
                setEditing(false);
              }}
            >
              Cancel
            </Button>
          ) : (
            <Button size="sm" onClick={() => setEditing(true)}>
              Edit
            </Button>
          )}
          <Button size="sm" variant="primary" disabled={!draft.trim()} onClick={() => void attempt(() => confirmDealLossReview(view.deal_id, { text: draft }), "Confirmed", onChanged)}>
            Confirm
          </Button>
        </span>
      </CardBody>
    </Card>
  );
}

/** The agent's read of the deal after its last meeting or email (spec 33.3). */
export function AssessmentCard({ view }: { view: DealCycleView }) {
  if (!view.assessment && !view.prep) return null;
  const a = (view.assessment ?? {}) as Record<string, unknown>;
  const meddpicc = (a.meddpicc ?? {}) as Record<string, { score?: unknown; evidence?: unknown; gap?: unknown }>;
  const prep = (view.prep ?? {}) as Record<string, unknown>;
  return (
    <Card>
      <Head title="Assessment" description={view.assessed_at ? `After the last activity, ${formatRelative(view.assessed_at)}` : undefined} />
      <CardBody className="flex flex-col gap-3 text-sm">
        {readable(a.learned) ? <p className="whitespace-pre-wrap break-words text-fg-muted">{readable(a.learned)}</p> : null}
        {Object.keys(meddpicc).length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-96 text-left text-xs">
              <thead className="text-fg-muted">
                <tr>
                  <th className="py-1 pr-3 font-medium">MEDDPICC</th>
                  <th className="py-1 pr-3 font-medium">Score</th>
                  <th className="py-1 pr-3 font-medium">Evidence</th>
                  <th className="py-1 font-medium">Gap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-fg">
                {Object.entries(meddpicc).map(([key, item]) => (
                  <tr key={key}>
                    <td className="py-1 pr-3 capitalize">{key.replace(/_/g, " ")}</td>
                    <td className="py-1 pr-3 tabular-nums">{String(item?.score ?? "")}</td>
                    <td className="py-1 pr-3 break-words">{String(item?.evidence ?? "")}</td>
                    <td className="py-1 break-words">{String(item?.gap ?? "")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {view.prep ? (
          <details data-tour="deal-prep">
            <summary className="cursor-pointer font-medium text-fg">Next-meeting prep</summary>
            <dl className="mt-2 flex flex-col gap-1 text-fg-muted">
              {Object.entries(prep).map(([key, value]) => (
                <div key={key} className="break-words">
                  <dt className="inline font-medium text-fg capitalize">{key.replace(/_/g, " ")}: </dt>
                  <dd className="inline">{readable(value)}</dd>
                </div>
              ))}
            </dl>
          </details>
        ) : null}
      </CardBody>
    </Card>
  );
}
