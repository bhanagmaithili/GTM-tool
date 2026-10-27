import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { getGetAccountQueryKey } from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignAccount } from "@/shared/api/legacy";
import { formatNumber, humanize } from "@/shared/lib/format";
import { Badge, Card, CardBody, CardHeader, KeyValue, Person, Select, Tooltip, toast } from "@/shared/ui";
import { EnrichmentStatus } from "./EnrichmentStatus";

function Sourced({ account, field, children }: { account: AccountDetail; field: string; children: ReactNode }) {
  const source = account.provenance[field];
  if (!source || children === "—") return <>{children}</>;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {children}
      <Tooltip content={source === "manual" ? "Edited by hand; enrichment won't overwrite it" : `From ${humanize(source)}`}>
        <span className="rounded bg-surface-overlay px-1 text-[10px] text-fg-muted uppercase">{source}</span>
      </Tooltip>
    </span>
  );
}

function OwnerSlot({ account, role, team, isAdmin }: { account: AccountDetail; role: "ae" | "sdr"; team?: TeamMember[]; isAdmin: boolean }) {
  const queryClient = useQueryClient();
  const current = role === "ae" ? account.owner : account.sdr;
  const assign = useMutation({
    mutationFn: (userId: string | null) => assignAccount(account.id, role, userId),
    onSuccess: () => {
      toast.success(role === "ae" ? "AE updated" : "SDR updated; their prospects follow the account");
      void queryClient.invalidateQueries({ queryKey: getGetAccountQueryKey(account.id) });
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the owner"),
  });
  if (!isAdmin) return <Person name={current?.name} />;
  return (
    <Select
      aria-label={role === "ae" ? "Account AE" : "Account SDR"}
      value={current?.id ?? ""}
      disabled={assign.isPending}
      onChange={(event) => assign.mutate(event.target.value || null)}
      className="h-8"
    >
      <option value="">Unassigned</option>
      {(team ?? []).map((member) => (
        <option key={member.id} value={member.id}>
          {member.name}
        </option>
      ))}
    </Select>
  );
}

interface Props {
  account: AccountDetail;
  team?: TeamMember[];
  isAdmin: boolean;
  canEdit: boolean;
}

export function AccountDetailsPanel({ account, team, isAdmin, canEdit }: Props) {
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader title="Owners" />
        <CardBody>
          <dl>
            <KeyValue label="AE">
              <OwnerSlot account={account} role="ae" team={team} isAdmin={isAdmin} />
            </KeyValue>
            <KeyValue label="SDR">
              <OwnerSlot account={account} role="sdr" team={team} isAdmin={isAdmin} />
            </KeyValue>
          </dl>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Company" />
        <CardBody>
          <dl>
            <KeyValue label="Industry"><Sourced account={account} field="industry">{account.industry ?? "—"}</Sourced></KeyValue>
            <KeyValue label="Employees"><Sourced account={account} field="employee_count">{formatNumber(account.employee_count)}</Sourced></KeyValue>
            <KeyValue label="Headquarters"><Sourced account={account} field="headquarters">{account.headquarters ?? "—"}</Sourced></KeyValue>
            <KeyValue label="Region">{account.region ?? "—"}</KeyValue>
            <KeyValue label="Funding"><Sourced account={account} field="funding_stage">{account.funding_stage ?? "—"}</Sourced></KeyValue>
            <KeyValue label="Ownership">{account.ownership_stage ?? "—"}</KeyValue>
            <KeyValue label="Investors">
              {[account.pe_investors, account.vc_investors, account.strategic_investors].filter(Boolean).join(" · ") || "—"}
            </KeyValue>
            <KeyValue label="Tech stack">
              {account.tech_stack.length ? (
                <span className="flex flex-wrap gap-1">
                  {account.tech_stack.slice(0, 12).map((tech) => (
                    <Badge key={tech}>{tech}</Badge>
                  ))}
                </span>
              ) : (
                "—"
              )}
            </KeyValue>
            <KeyValue label="Domains">{[account.domain, ...account.additional_domains].join(", ")}</KeyValue>
          </dl>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Enrichment" />
        <CardBody>
          <EnrichmentStatus accountId={account.id} canEdit={canEdit} />
        </CardBody>
      </Card>
    </div>
  );
}
