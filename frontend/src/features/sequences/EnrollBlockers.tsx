import { useState } from "react";

import type { EnrollCheck } from "@/shared/api/generated/model";
import { Button, Field, Input, Tag } from "@/shared/ui";
import { people } from "./labels";

// The judgement calls an AE, SDR or admin can make, in the words of the rule that held them back. The first few are a person's or an account's own
// "no", which only the account's AE or SDR (or an admin) can go past.
const GROUPS: Record<string, string> = {
  do_not_contact: "Marked do not contact",
  unsubscribed: "Opted out of email",
  not_interested: "Marked not interested",
  replied: "Already replied",
  meeting_booked: "A meeting is booked",
  account_dnd: "Their account is marked do not contact",
  cooldown: "In cool-down",
  replied_well: "Replied well recently",
  teammate: "Contacted by a teammate",
  open_deal: "Their account has an open deal",
  late_deal: "Their account has a deal in a late stage",
  on_deal: "On an open deal",
  set_aside: "Their account is set aside",
  customer: "Their account is a customer",
  below_director: "Below Director",
  ceo: "A CEO: add them on their own",
};
const MIN_REASON = 5;
const OPT_OUTS = ["do_not_contact", "unsubscribed", "account_dnd"];
const THEIR_NO = [...OPT_OUTS, "not_interested", "replied", "meeting_booked"];
const firstBlocker = (row: EnrollCheck) => row.blockers?.[0];

function Reason({ count, optOut, onSave, onCancel }: { count: number; optOut: boolean; onSave: (reason: string) => void; onCancel: () => void }) {
  const [reason, setReason] = useState("");
  const ready = reason.trim().length >= MIN_REASON;
  return (
    <form
      className="mt-1.5 flex flex-col gap-1.5 rounded-md bg-surface-raised p-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready) onSave(reason.trim());
      }}
    >
      <Field label={`Why should ${count === 1 ? "they" : `these ${count}`} join anyway?`} hint={`It goes on their timeline and in the access log, with your name${optOut ? " and what they opted out of" : ""}. They only join: every email still waits for a rep's approval.`}>
        <Input autoFocus value={reason} maxLength={300} onChange={(event) => setReason(event.target.value)} placeholder="Spoke to Sam, who's handed this over" />
      </Field>
      <div className="flex justify-end gap-1">
        <Button type="button" size="xs" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" size="xs" disabled={!ready}>
          Override {people(count)}
        </Button>
      </div>
    </form>
  );
}

interface Props {
  rows: EnrollCheck[];
  overrides: Record<string, string>;
  onOverride: (ids: string[], reason: string) => void;
  onUndo: (ids: string[]) => void;
}

/** Who can't join and why, by what holds them back. Whoever may judge it can override a person or the whole group, with a reason. */
export function EnrollBlockers({ rows, overrides, onOverride, onUndo }: Props) {
  const [asking, setAsking] = useState<{ group: string; ids: string[] } | null>(null);
  const keys = Object.keys(GROUPS).filter((key) => rows.some((row) => firstBlocker(row) === key));
  const fixed = rows.filter((row) => !GROUPS[firstBlocker(row) ?? ""]);

  return (
    <div className="flex max-h-72 flex-col divide-y divide-line-subtle overflow-y-auto rounded-md border border-line">
      {keys.map((key) => {
        const group = rows.filter((row) => firstBlocker(row) === key);
        const open = group.filter((row) => row.can_override && !overrides[row.prospect_id]).map((row) => row.prospect_id);
        const anyone = group.some((row) => row.can_override);
        const taken = group.filter((row) => row.can_override && overrides[row.prospect_id]).map((row) => row.prospect_id);
        return (
          <section key={key} aria-label={GROUPS[key]} className="px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-medium text-fg">
                {GROUPS[key]} <span className="font-normal text-fg-muted tabular-nums">· {group.length}</span>
              </h3>
              {open.length ? (
                <Button size="xs" onClick={() => setAsking({ group: key, ids: open })}>
                  {open.length > 1 ? `Override all ${open.length}` : "Override"}
                </Button>
              ) : taken.length > 1 ? (
                <Button size="xs" variant="ghost" onClick={() => onUndo(taken)}>
                  Undo all {taken.length}
                </Button>
              ) : null}
            </div>
            {anyone ? null : (
              <p className="text-xs text-fg-muted">{THEIR_NO.includes(key) ? "Only the account's AE or SDR, or an admin, can add them past this." : "Only their AE, their SDR or an admin can override this."}</p>
            )}
            <ul className="mt-1">
              {group.map((row) => {
                const why = row.can_override ? overrides[row.prospect_id] : undefined;
                return (
                  <li key={row.prospect_id} className="py-0.5">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="min-w-0">
                        <span className="text-fg">{row.name}</span> <span className="text-fg-muted">· {row.reason}</span>
                      </span>
                      {why ? (
                        <button type="button" className="shrink-0 text-xs font-medium text-accent hover:underline" onClick={() => onUndo([row.prospect_id])} aria-label={`Undo override for ${row.name}`}>
                          Undo
                        </button>
                      ) : row.can_override && group.length > 1 ? (
                        <button type="button" className="shrink-0 text-xs font-medium text-accent hover:underline" onClick={() => setAsking({ group: key, ids: [row.prospect_id] })} aria-label={`Override for ${row.name}`}>
                          Override
                        </button>
                      ) : null}
                    </div>
                    {row.also?.length ? <p className="text-xs text-fg-muted">Also: {row.also.join(" ")}</p> : null}
                    {why ? (
                      <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
                        <Tag color="amber">Overriding</Tag> {why}
                      </p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            {asking?.group === key ? (
              <Reason
                key={asking.ids.join()}
                count={asking.ids.length}
                optOut={OPT_OUTS.includes(key)}
                onCancel={() => setAsking(null)}
                onSave={(reason) => {
                  onOverride(asking.ids, reason);
                  setAsking(null);
                }}
              />
            ) : null}
          </section>
        );
      })}
      {fixed.length ? (
        <section aria-label="Can't be added" className="px-3 py-2">
          <h3 className="font-medium text-fg">
            Can&apos;t be added <span className="font-normal text-fg-muted tabular-nums">· {fixed.length}</span>
          </h3>
          <ul className="mt-1">
            {fixed.map((row) => (
              <li key={row.prospect_id} className="py-0.5">
                <span className="text-fg">{row.name}</span> <span className="text-fg-muted">· {row.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
