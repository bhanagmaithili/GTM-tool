import type { ProspectListItem } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Tag, Tooltip } from "@/shared/ui";
import { EMAIL_ELSEWHERE, roleOf } from "./agentFields";
import { ProspectReviewActions } from "./ProspectReviewActions";

/** The part they play at the account, as prospecting says; blank rather than guessed. */
export function BuyingRoleTag({ value }: { value: string | null | undefined }) {
  const role = roleOf(value);
  if (!role) return null;
  return <Tag color={role.color}>{role.label}</Tag>;
}

type Flagged = Pick<ProspectListItem, "do_not_contact" | "prospect_status" | "email_status" | "cooldown_until"> & {
  id?: string;
  sdr?: ProspectListItem["sdr"];
  owner?: ProspectListItem["owner"];
};

interface Props {
  prospect: Flagged & { do_not_contact_reason?: string | null };
  now: Date;
}

/** What a rep has to know before reaching out: they said no, nobody has approved them, or they may have left. */
export function ProspectFlags({ prospect: p, now }: Props) {
  const coolingDown = Boolean(p.cooldown_until && new Date(p.cooldown_until) > now);
  return (
    <>
      {p.do_not_contact ? (
        <Tooltip content={p.do_not_contact_reason || "Don't call or email them."}>
          <span className="shrink-0">
            <Tag color="red">Do not contact</Tag>
          </span>
        </Tooltip>
      ) : null}
      {p.prospect_status === "pending_review" ? (
        <Tooltip content="They get no campaign drafts until someone approves them.">
          <span className="shrink-0">
            <Tag color="amber">Waiting for review</Tag>
          </span>
        </Tooltip>
      ) : null}
      {p.prospect_status === "pending_review" && p.id ? <ProspectReviewActions prospectId={p.id} sdrId={p.sdr?.id} ownerId={p.owner?.id} /> : null}
      {p.prospect_status === "rejected" ? (
        <Tooltip content="Someone turned them down, so they get no campaign drafts.">
          <span className="shrink-0">
            <Tag>Rejected</Tag>
          </span>
        </Tooltip>
      ) : null}
      {p.email_status === EMAIL_ELSEWHERE ? (
        <Tooltip content="Their email is at another company, so they may have left. Campaigns won't email it.">
          <span className="shrink-0">
            <Tag color="amber">May have left</Tag>
          </span>
        </Tooltip>
      ) : null}
      {coolingDown ? (
        <Tooltip content="They were emailed recently, so no new campaign starts before this date.">
          <span className="shrink-0">
            <Tag color="blue">Cool-down to {formatDate(p.cooldown_until as string)}</Tag>
          </span>
        </Tooltip>
      ) : null}
    </>
  );
}
