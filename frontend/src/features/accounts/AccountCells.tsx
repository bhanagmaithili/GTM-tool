import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { tierColor as sourcingTierColor } from "@/features/sourcing/runLabels";
import type { AccountListItem, AccountOptions, PersonRef, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignAccount } from "@/shared/api/legacy";
import { Person, PersonPicker, Popover, PopoverContent, PopoverTrigger, Tag, Tooltip, toast } from "@/shared/ui";
import { INTENT_LABELS, agentIntentColor, labelFor, statusColor } from "./labels";
import { useRefreshAccounts } from "./useRefreshAccounts";

const OLD_FIT = "From the old scorer, before the agents. It isn't the qualification rule Sourcing 1 uses.";

/** Sourcing 1's fit where it has run on the account; otherwise the old scorer's, labelled so nobody reads it as the agent's. */
export function FitTag({ account }: { account: Pick<AccountListItem, "sourcing_tier" | "sourcing_fit" | "icp_score"> }) {
  const { sourcing_tier: tier, sourcing_fit: fit, icp_score: old } = account;
  if (tier || fit !== null) {
    return (
      <Tooltip content="Sourcing 1's read, from its research on this account">
        <span>
          <Tag color={sourcingTierColor(tier)}>{[tier ? `Tier ${tier}` : null, fit !== null ? `${fit}/10` : null].filter(Boolean).join(" · ")}</Tag>
        </span>
      </Tooltip>
    );
  }
  if (old === null) return <span className="text-fg-subtle">Unscored</span>;
  return (
    <Tooltip content={OLD_FIT}>
      <span className="text-xs whitespace-nowrap text-fg-muted">Old fit {old}</span>
    </Tooltip>
  );
}

/** Intent 1's score and any open alert, with Recotap's read beneath as the input it is. */
export function IntentCell({ account }: { account: Pick<AccountListItem, "agent_intent_score" | "agent_intent_trend" | "high_intent_title" | "intent" | "intent_score" | "journey_stage"> }) {
  const { agent_intent_score: score, agent_intent_trend: trend, high_intent_title: alert, intent, intent_score: recotap, journey_stage: journey } = account;
  if (score === null && !alert && !intent && !journey) return <span className="text-fg-subtle">—</span>;
  return (
    <span className="flex flex-col items-start gap-0.5">
      {alert ? (
        <Tooltip content={alert}>
          <span>
            <Tag color="red">High intent</Tag>
          </span>
        </Tooltip>
      ) : null}
      {score !== null ? (
        <Tooltip content="Intent 1's latest score. 6 or more is high intent.">
          <span>
            <Tag color={agentIntentColor(score)}>
              {score}/10{trend ? ` · ${trend}` : ""}
            </Tag>
          </span>
        </Tooltip>
      ) : null}
      {intent || journey ? (
        <Tooltip content="Recotap's read of their activity, and where they are in the journey: one input to Intent 1, not its answer">
          <span className="text-xs whitespace-nowrap text-fg-muted">
            Recotap{intent ? ` ${INTENT_LABELS[intent]} ${recotap}` : ""}
            {journey ? ` · ${journey}` : ""}
          </span>
        </Tooltip>
      ) : null}
    </span>
  );
}

interface OwnerCellProps {
  accountId: string;
  role: "ae" | "sdr";
  person: PersonRef | null;
  team: TeamMember[] | undefined;
  canAssign: boolean;
  /** In a list row, an empty slot stays blank until the row is hovered. */
  compact?: boolean;
  /** A shared account's marketing AE or SDR, which only its marketing prospects follow. */
  marketing?: boolean;
}

/** An account's AE or SDR; admins reassign from a picker right in the cell. */
export function OwnerCell({ accountId, role, person, team, canAssign, compact = false, marketing = false }: OwnerCellProps) {
  const refresh = useRefreshAccounts();
  const [open, setOpen] = useState(false);
  const assign = useMutation({
    mutationFn: (userId: string | null) => assignAccount(accountId, role, userId, marketing ? "marketing" : undefined),
    onSuccess: () => {
      const slot = `${marketing ? "Marketing " : ""}${role === "ae" ? "AE" : "SDR"}`;
      toast.success(role === "ae" ? `${slot} updated` : `${slot} updated; ${marketing ? "its marketing prospects follow" : "the account's prospects follow"}`);
      refresh(accountId);
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the owner"),
  });
  if (!canAssign) return compact && !person ? <span className="text-fg-subtle">—</span> : <Person name={person?.name} />;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={`Change ${role === "ae" ? "AE" : "SDR"}`}
          disabled={assign.isPending}
          className="group/cell -mx-1.5 flex min-h-7 max-w-full min-w-0 items-center rounded-md px-1.5 py-1 hover:bg-surface-overlay disabled:opacity-60"
        >
          {compact && !person && !assign.isPending ? (
            <span className="text-fg-subtle opacity-0 group-hover/row:opacity-100 group-focus-visible/cell:opacity-100">Assign</span>
          ) : (
            <Person name={assign.isPending ? "Saving…" : person?.name} />
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-60">
        <PersonPicker
          people={team}
          preferRole={role}
          currentId={person?.id}
          onPick={(userId) => {
            setOpen(false);
            if (userId !== (person?.id ?? null)) assign.mutate(userId);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}

interface StatusCellProps {
  status: string | null;
  options: AccountOptions | undefined;
  onEdit?: () => void;
}

/** The account's status; a click opens the status dialog when you may change it. */
export function StatusCell({ status, options, onEdit }: StatusCellProps) {
  const tag = status ? (
    <Tag color={statusColor(status)} dot>
      {labelFor(options?.statuses, status)}
    </Tag>
  ) : (
    <span className="text-fg-subtle opacity-0 group-hover/row:opacity-100 group-focus-visible/cell:opacity-100">Set status</span>
  );
  if (!onEdit) return status ? tag : <span className="text-fg-subtle">—</span>;
  return (
    <button type="button" onClick={onEdit} aria-label="Change status" className="group/cell -mx-1.5 flex min-h-7 items-center rounded-md px-1.5 py-1 hover:bg-surface-overlay">
      {tag}
    </button>
  );
}
