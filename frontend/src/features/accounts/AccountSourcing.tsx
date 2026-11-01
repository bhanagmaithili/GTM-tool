import { ChevronRight, FileSearch } from "lucide-react";
import { useState } from "react";

import { EvidenceDetails } from "@/features/sourcing/EvidenceDetails";
import { scoreColor } from "@/features/sourcing/evidence";
import { tierColor, verdictTone } from "@/features/sourcing/runLabels";
import { useGetAccountSourcing } from "@/shared/api/generated/accounts/accounts";
import { Badge, Button, Card, CardBody, CardHeader, Skeleton, Tag, Tooltip } from "@/shared/ui";

function Why({ label, text }: { label: string; text: string | null | undefined }) {
  if (!text) return null;
  return (
    <div className="text-sm">
      <p className="text-xs font-medium text-fg-muted">{label}</p>
      <p className="break-words text-fg">{text}</p>
    </div>
  );
}

/** What Sourcing 1 found when it qualified the account: the verdict, why, and the evidence behind each claim. */
export function AccountSourcing({ accountId }: { accountId: string }) {
  const sourcing = useGetAccountSourcing(accountId);
  const [open, setOpen] = useState(false);
  if (sourcing.isLoading) return <Skeleton className="h-24" />;
  const found = sourcing.data;
  if (!found) return null;

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
            <Tooltip content="From Sourcing 1, the agent that finds and qualifies accounts">
              <span className="inline-flex items-center gap-2">
                <FileSearch aria-hidden className="size-4 text-fg-muted" /> Sourcing research
              </span>
            </Tooltip>
            {found.verdict ? <Badge tone={verdictTone(found.verdict)}>{found.verdict}</Badge> : null}
            {found.tier ? <Tag color={tierColor(found.tier)}>Tier {found.tier}</Tag> : null}
            {found.icp_fit !== null ? <Tag color={scoreColor(found.icp_fit)}>Fit {found.icp_fit}/10</Tag> : null}
            <Tag>{found.motion}</Tag>
            {found.lead_package ? <Tag>{found.lead_package}</Tag> : null}
          </span>
        }
      />
      <CardBody className="flex flex-col gap-3">
        {found.reason ? <p className="text-sm break-words text-fg">{found.reason}</p> : null}
        <Why label="Why it fits" text={found.icp_why} />
        <Why label="Why now" text={found.intent_why} />
        <Button size="sm" variant="ghost" className="self-start" aria-expanded={open} onClick={() => setOpen(!open)}>
          <ChevronRight className={open ? "rotate-90" : undefined} /> {open ? "Hide the evidence" : "Full evidence"}
        </Button>
      </CardBody>
      {open ? (
        <div className="border-t border-line-subtle">
          <EvidenceDetails account={found} />
        </div>
      ) : null}
    </Card>
  );
}
