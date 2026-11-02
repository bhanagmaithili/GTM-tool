import { useCheckIntent } from "@/features/intent/useCheckIntent";
import type { AccountDetail, AccountPatch } from "@/shared/api/generated/model";
import { AccountBrief } from "./overview/AccountBrief";
import { Committee } from "./overview/Committee";
import { NowCard } from "./overview/NowCard";
import { WhyNow } from "./overview/WhyNow";

interface Props {
  account: AccountDetail;
  canEdit: boolean;
  /** Who may set the owners here. */
  canAssign: boolean;
  isOwner: boolean;
  /** Anyone on the team (not view-as) may turn the research's next steps into tasks. */
  canWriteBrief: boolean;
  save: (field: Exclude<keyof AccountPatch, "version">, value: string | null) => Promise<unknown>;
  openTab: (tab: string) => void;
  onEvidence: () => void;
  onSequence: () => void;
}

/** The first screen answers who they are (header), where we stand, why now and who we know there; a block with nothing to say steps aside. */
export function AccountOverview({ account, canEdit, canAssign, isOwner, canWriteBrief, save, openTab, onEvidence, onSequence }: Props) {
  const checking = useCheckIntent();
  return (
    <div className="flex flex-col gap-8 py-5">
      <NowCard
        account={account}
        canAssign={canAssign}
        canEdit={canEdit}
        isOwner={isOwner}
        onAssign={() => document.querySelector<HTMLElement>('aside [aria-label="Change AE"]')?.click()}
        onSequence={onSequence}
        onNote={() => openTab("activity")}
      />
      <WhyNow accountId={account.id} onEvidence={onEvidence} onCheck={canEdit ? () => void checking.check({ account_id: account.id }) : undefined} />
      <Committee account={{ id: account.id, name: account.name }} openTab={openTab} />
      <AccountBrief account={account} canEdit={canEdit} canAct={canWriteBrief} save={save} />
    </div>
  );
}
