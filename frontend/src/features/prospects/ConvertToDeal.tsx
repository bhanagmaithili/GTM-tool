import { useMemo } from "react";

import { NewDealDialog } from "@/features/deals/NewDealDialog";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import type { MeRead, ProspectDetail, TeamMember } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";
import { convertedDealName } from "./convert";

interface Props {
  prospect: ProspectDetail;
  onClose: () => void;
  onCreated: (dealId: string, dealName: string) => void;
  me: MeRead | undefined;
  team: TeamMember[] | undefined;
}

/** A new deal pre-filled from the prospect (name, account, owners, the conversion stage), for review before it's created. */
export function ConvertToDeal({ prospect, onClose, onCreated, me, team }: Props) {
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const name = convertedDealName(prospect);
  const initial = useMemo(() => ({ name, ae: prospect.owner?.id ?? "", sdr: prospect.sdr?.id ?? "" }), [name, prospect.owner?.id, prospect.sdr?.id]);
  const account = useMemo(() => (prospect.account ? { id: prospect.account.id, name: prospect.account.name } : undefined), [prospect.account]);
  const stage = options?.stage_rules.find((rule) => hasFlag(options.stage_rules, rule.value, "starts_converted_prospects"))?.value;
  return (
    <NewDealDialog
      open
      onOpenChange={(open) => !open && onClose()}
      options={options}
      team={team}
      me={me}
      stage={stage}
      account={account}
      initial={initial}
      onCreated={onCreated}
    />
  );
}
