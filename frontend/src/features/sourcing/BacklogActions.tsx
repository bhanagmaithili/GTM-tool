import { Flame } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { resolveIntentAlert, snoozeIntentAlert } from "@/shared/api/generated/intent/intent";
import { assignSourcedAccounts, assignSourcedAccountsSdr, dismissSourcedAccounts, previewBacklogMoves, snoozeSourcedAccounts } from "@/shared/api/generated/sourcing/sourcing";
import type { ActionItem, MovePreview, PersonRef, ReviewResult } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { updateDeal } from "@/shared/api/legacy";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Field, Input, PersonPicker, Popover, PopoverContent, PopoverTrigger, Textarea, toast } from "@/shared/ui";
import { CollapsibleCard } from "./CollapsibleCard";
import { reportError, reportResult, useRefreshSourcing } from "./useRefreshSourcing";

const FIVE_MINUTES = 5 * 60_000;

function tomorrow(): string {
  const day = new Date();
  day.setDate(day.getDate() + 1);
  return day.toISOString().slice(0, 10);
}

function plural(count: number): string {
  return count === 1 ? "1 account" : `${formatNumber(count)} accounts`;
}

export function AssignButton({ ids, dealId, label, variant, partnerFirst, onDone }: { ids: string[]; dealId?: string; label: string; variant?: "primary"; partnerFirst?: boolean; onDone: () => void }) {
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const refresh = useRefreshSourcing();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  // Spec 51.2: prospects still waiting for review. Annie normally clears them first; anything left goes to the AE.
  const [waiting, setWaiting] = useState<{ aeId: string; message: string } | null>(null);
  // A pick that would take the account to the other side (Sales or Partnerships) asks first; nothing moves until it's confirmed (A9b).
  const [moving, setMoving] = useState<{ aeId: string; previews: MovePreview[] } | null>(null);
  const assign = async (aeId: string | null, anyway = false, move?: { motion: string }) => {
    setOpen(false);
    setWaiting(null);
    setMoving(null);
    if (!aeId) return;
    setBusy(true);
    try {
      if (!dealId && !move) {
        const previews = await previewBacklogMoves({ ids, ae_id: aeId });
        if (previews.length) {
          setMoving({ aeId, previews });
          setBusy(false);
          return;
        }
      }
      const name = team?.find((member) => member.id === aeId)?.name ?? "The AE";
      if (dealId) {
        await updateDeal(dealId, { assigned_to_id: aeId });
        toast.success(`${name} now owns this deal`);
      } else {
        const body = move ? { ids, ae_id: aeId, assign_anyway: anyway, confirm_move: true, move_motion: move.motion } : { ids, ae_id: aeId, assign_anyway: anyway };
        reportResult(await assignSourcedAccounts(body), (count) => `${name} now has ${plural(count)}`);
      }
      onDone();
      refresh();
    } catch (error) {
      if (!dealId && isApiError(error) && error.status === 409) setWaiting({ aeId, message: error.message });
      else reportError(error, "Couldn't assign that");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <WaitingDialog message={waiting?.message ?? null} onClose={() => setWaiting(null)} onAnyway={() => waiting && void assign(waiting.aeId, true)} />
      <MoveDialog moving={moving} onClose={() => setMoving(null)} onConfirm={(motion) => moving && void assign(moving.aeId, false, { motion })} />
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button size="sm" variant={variant} disabled={busy}>
            {label}
          </Button>
        </PopoverTrigger>
        <PopoverContent side="top" className="w-60">
          <PersonPicker people={team} preferRole="ae" partnerFirst={partnerFirst} allowUnassigned={false} onPick={(aeId) => void assign(aeId)} />
        </PopoverContent>
      </Popover>
    </>
  );
}

/** Annie's Assign SDR, next to Assign AE. It changes only the SDR: the account takes them within a minute of there being one, with its prospects. */
export function AssignSdrButton({ ids, suggested, variant, tour, partnerFirst, onDone }: { ids: string[]; suggested?: PersonRef | null; variant?: "primary"; tour?: string; partnerFirst?: boolean; onDone: () => void }) {
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const refresh = useRefreshSourcing();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const assign = async (sdrId: string | null) => {
    setOpen(false);
    if (!sdrId) return;
    setBusy(true);
    try {
      const name = team?.find((member) => member.id === sdrId)?.name ?? "The SDR";
      reportResult(await assignSourcedAccountsSdr({ ids, sdr_id: sdrId }), (count) => `${name} is the SDR on ${plural(count)}`);
      onDone();
      refresh();
    } catch (error) {
      reportError(error, "Couldn't assign the SDR");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant={variant} disabled={busy} data-tour={tour}>
          Assign SDR
        </Button>
      </PopoverTrigger>
      <PopoverContent side="top" className="w-60">
        {suggested ? (
          <Button size="sm" variant="secondary" className="mb-2 w-full" onClick={() => void assign(suggested.id)}>
            Suggested: {suggested.name}
          </Button>
        ) : null}
        <PersonPicker people={team} preferRole="sdr" partnerFirst={partnerFirst} allowUnassigned={false} onPick={(sdrId) => void assign(sdrId)} />
      </PopoverContent>
    </Popover>
  );
}

/** The confirmation before an account moves to the other side: what moves, what stops, what stays, and the motion it takes there. */
function MoveDialog({ moving, onClose, onConfirm }: { moving: { aeId: string; previews: MovePreview[] } | null; onClose: () => void; onConfirm: (motion: string) => void }) {
  const first = moving?.previews[0];
  const [motion, setMotion] = useState("");
  useEffect(() => setMotion(first?.default_motion ?? ""), [first?.default_motion, first?.id]);
  const toSales = first?.to_side === "sales";
  return (
    <Dialog
      open={moving !== null}
      onOpenChange={(next) => !next && onClose()}
      title={toSales ? "Move to Sales?" : "Move to Partnerships?"}
      description="An account lives on one side only. Nothing moves until you confirm."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={() => onConfirm(motion || first?.default_motion || "")}>
            {toSales ? "Move to Sales" : "Move to Partnerships"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm text-fg">
        {moving?.previews.map((preview) => (
          <div key={preview.id} className="flex flex-col gap-1">
            <p className="font-medium">{preview.message}</p>
            <p className="text-fg-muted">
              Moves: the account and {plural2(preview.people, "person", "people")}. Stops, not deleted: {plural2(preview.open_campaigns, "open campaign")} and {plural2(preview.open_drafts, "draft")}.
            </p>
            {preview.open_deals.length ? (
              <p className="text-fg-muted">
                Open deals stay where they are: {preview.open_deals.map((deal) => `${deal.name} (${deal.stage}, ${deal.side === "partner" ? "Partnerships" : "Sales"})`).join(", ")}.
              </p>
            ) : null}
          </div>
        ))}
        <Field label={toSales ? "Sales motion" : "Partnerships motion"}>
          <select className="h-8 rounded-md border border-line bg-surface px-2 text-sm" value={motion} onChange={(event) => setMotion(event.target.value)}>
            {(first?.motions ?? []).map((value) => (
              <option key={value} value={value}>
                {value}
                {value === first?.default_motion ? " (default)" : ""}
              </option>
            ))}
          </select>
        </Field>
      </div>
    </Dialog>
  );
}

function plural2(count: number, one: string, many = `${one}s`): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`;
}

function WaitingDialog({ message, onClose, onAnyway }: { message: string | null; onClose: () => void; onAnyway: () => void }) {
  return (
    <Dialog
      open={message !== null}
      onOpenChange={(next) => !next && onClose()}
      title="Prospects still waiting"
      description="Approve or reject them on the account first, or assign anyway and the AE decides them."
      footer={
        <>
          <Button onClick={onClose}>Review first</Button>
          <Button variant="primary" onClick={onAnyway}>
            Assign anyway
          </Button>
        </>
      }
    >
      <p className="text-sm text-fg">{message}</p>
    </Dialog>
  );
}

export type SetAside = "snooze" | "dismiss";

/** Assign, Snooze and Dismiss right on the row, as Account Research has its decisions. The checkboxes still do the same in bulk. */
export function BacklogRowActions({ id, suggestedSdr, tour, partnerFirst, onSetAside, onDone }: { id: string; suggestedSdr?: PersonRef | null; tour?: string; partnerFirst?: boolean; onSetAside: (kind: SetAside) => void; onDone: () => void }) {
  // The picker opens in a portal, but its clicks still bubble through React to the row.
  return (
    <span className="flex items-center gap-1" data-row-action onClick={(event) => event.stopPropagation()}>
      <AssignButton ids={[id]} label="Assign to AE" partnerFirst={partnerFirst} onDone={onDone} />
      <AssignSdrButton ids={[id]} suggested={suggestedSdr} tour={tour} partnerFirst={partnerFirst} onDone={onDone} />
      <Button size="sm" variant="ghost" onClick={() => onSetAside("snooze")}>
        Snooze
      </Button>
      <Button size="sm" variant="ghost" onClick={() => onSetAside("dismiss")}>
        Dismiss
      </Button>
    </span>
  );
}

/** Snooze or dismiss, the two that need a word from the person. */
export function SetAsideDialog({ ids, name, alertId, kind, onClose, onDone }: { ids: string[]; name?: string; alertId?: string | null; kind: SetAside | null; onClose: () => void; onDone: () => void }) {
  const refresh = useRefreshSourcing();
  const [until, setUntil] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    setUntil("");
    setReason("");
  }, [kind]);
  const save = async () => {
    setSaving(true);
    try {
      if (alertId) {
        if (kind === "snooze") await snoozeIntentAlert(alertId, { until });
        else await resolveIntentAlert(alertId, { note: reason });
        toast.success(kind === "snooze" ? "Snoozed" : "Dismissed");
      } else {
        const result: ReviewResult = kind === "snooze" ? await snoozeSourcedAccounts({ ids, until }) : await dismissSourcedAccounts({ ids, reason });
        reportResult(result, (count) => `${kind === "snooze" ? "Snoozed" : "Dismissed"} ${plural(count)}`);
      }
      onDone();
      refresh();
      onClose();
    } catch (error) {
      reportError(error, "That didn't go through");
    } finally {
      setSaving(false);
    }
  };
  const ready = kind === "snooze" ? Boolean(until) : Boolean(reason.trim());
  return (
    <Dialog
      open={kind !== null}
      onOpenChange={(open) => !open && onClose()}
      title={alertId ? (kind === "snooze" ? "Snooze this alert" : "Dismiss this alert") : kind === "snooze" ? `Snooze ${name ?? plural(ids.length)}` : `Dismiss ${name ?? plural(ids.length)}`}
      description={alertId ? (kind === "snooze" ? "It comes back to this card on this day." : "The alert closes. The deal stays as it is.") : kind === "snooze" ? (name ? "It comes back to the backlog on this day." : "They come back to the backlog on this day.") : name ? "It leaves the backlog and stays out of research." : "They leave the backlog and stay out of research."}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || !ready} onClick={save}>
            {kind === "snooze" ? "Snooze" : "Dismiss"}
          </Button>
        </>
      }
    >
      {kind === "snooze" ? (
        <Field label="Until">
          <Input type="date" min={tomorrow()} value={until} onChange={(event) => setUntil(event.target.value)} />
        </Field>
      ) : (
        <Field label="Why?">
          <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} />
        </Field>
      )}
    </Dialog>
  );
}

/** Hot accounts nobody owns: the one thing on this tab that shouldn't wait for the quarter. */
export function ActionItemsCard({ items }: { items: ActionItem[] }) {
  const [aside, setAside] = useState<{ item: ActionItem; kind: "snooze" | "dismiss" } | null>(null);
  if (!items.length) return null;
  return (
    <CollapsibleCard title="Needs an owner on priority" icon={<Flame aria-hidden className="size-4 text-danger" />} count={items.length} storageKey="backlog-card-priority" className="border-tag-red-fg/30">
      <ul className="divide-y divide-line-subtle">
        {items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5">
            <div className="min-w-0 flex-1 basis-64">
              <p className="truncate text-sm font-medium text-fg">
                {item.deal_id ? (
                  <Link to={`/deals/${item.deal_id}`} className="hover:underline">
                    {item.company_name}
                  </Link>
                ) : (
                  item.company_name
                )}{" "}
                <span className="font-normal text-fg-muted">{item.domain}</span>
              </p>
              <p className="text-xs break-words text-fg-muted">
                {item.trigger}
                {item.why_now ? `: ${item.why_now}` : ""}
                {item.evidence_url ? (
                  <>
                    {" · "}
                    <a href={item.evidence_url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
                      Evidence
                    </a>
                  </>
                ) : null}
                {item.suggested_ae ? ` · Suggested: ${item.suggested_ae.name}` : ""}
              </p>
            </div>
            <div className="flex items-center gap-1">
              <AssignButton ids={[item.id]} dealId={item.deal_id ?? undefined} label="Assign to AE" variant="primary" onDone={() => undefined} />
              <Button size="sm" variant="ghost" onClick={() => setAside({ item, kind: "snooze" })}>
                Snooze
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setAside({ item, kind: "dismiss" })}>
                Dismiss
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <SetAsideDialog ids={aside ? [aside.item.id] : []} alertId={aside?.item.alert_id} kind={aside?.kind ?? null} onClose={() => setAside(null)} onDone={() => undefined} />
    </CollapsibleCard>
  );
}
