import { keepPreviousData } from "@tanstack/react-query";
import { UserCheck, UserRoundPlus } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useListMarketingAccounts } from "@/shared/api/generated/marketing/marketing";
import type { MarketingAccount, PickupCounts, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignAccounts } from "@/shared/api/legacy";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Button, Card, CardHeader, EmptyState, ErrorState, PersonPicker, Popover, PopoverContent, PopoverTrigger, Segmented, Skeleton, Tag, toast } from "@/shared/ui";
import { DealStage } from "./DealStage";
import { duration } from "./format";
import { useRefreshMarketing } from "./useRefreshMarketing";

type View = "pickup" | "unassigned" | "demo";
const PAGE = 20;

function PickupState({ lead, windowHours, now }: { lead: MarketingAccount; windowHours: number; now: number }) {
  if (lead.pickup === "unassigned") return <Tag color="amber">Unassigned</Tag>;
  const since = new Date(lead.assigned_at ?? lead.added_at).getTime();
  if (lead.pickup === "overdue") {
    return (
      <Tag color="red">
        No touch {duration((now - since) / 3_600_000)} after hand-off{lead.nudged ? " · nudged" : ""}
      </Tag>
    );
  }
  return <Tag>{`Assigned ${formatRelative(new Date(since))}, ${duration(windowHours - (now - since) / 3_600_000)} left`}</Tag>;
}

function DemoState({ lead }: { lead: MarketingAccount }) {
  if (!lead.sdr && !lead.owner) return <Tag color="amber">Unassigned</Tag>;
  return lead.first_touch_at ? <Tag color="blue">First touch {formatRelative(lead.first_touch_at)}</Tag> : <Tag>Not touched yet</Tag>;
}

function AssignSdr({ lead, team, onDone }: { lead: MarketingAccount; team: TeamMember[] | undefined; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const assign = async (userId: string | null) => {
    setOpen(false);
    try {
      // From Marketing Inbound: a shared account gets its marketing SDR, and only its marketing prospects follow.
      await assignAccounts([lead.id], "sdr", userId, "marketing");
      toast.success(`${lead.name} handed to ${team?.find((member) => member.id === userId)?.name ?? "the SDR"}`, { description: "They get the usual assignment email." });
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The account wasn't assigned");
    }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant="ghost">
          <UserRoundPlus /> Assign SDR
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-60" align="end">
        <PersonPicker people={team} preferRole="sdr" onPick={(userId) => void assign(userId)} />
      </PopoverContent>
    </Popover>
  );
}

interface Props {
  days: number;
  pickup: PickupCounts;
  windowHours: number;
  /** Admins and the marketing role hand unassigned leads to an SDR right here. */
  team?: TeamMember[];
}

/** Proof of hand-off: leads nobody has touched yet, oldest first, and leads still waiting for a demo. */
export function PickupQueue({ days, pickup, windowHours, team }: Props) {
  const refresh = useRefreshMarketing();
  // The daily "no SDR yet" notice links here with ?view=unassigned, so the list it counts is the one on screen.
  const [params] = useSearchParams();
  const [view, setView] = useState<View>(params.get("view") === "unassigned" ? "unassigned" : "pickup");
  const [shown, setShown] = useState(PAGE);
  const leads = useListMarketingAccounts(view === "unassigned" ? { days, pickup: "unassigned" } : { days, missing: view === "pickup" ? "touched" : "demo_scheduled" }, { query: { placeholderData: keepPreviousData } });
  const rows = leads.data ?? [];
  const waiting = pickup.unassigned + pickup.waiting + pickup.overdue;
  const now = Date.now();

  return (
    <Card className="min-w-0">
      <CardHeader
        className="h-auto min-h-10 flex-wrap gap-y-1.5 py-1.5"
        title={
          <span className="inline-flex items-center gap-2">
            <UserCheck aria-hidden className="size-4 text-fg-muted" /> Hand-off
          </span>
        }
        actions={
          <Segmented
            label="Which leads"
            options={[
              { value: "pickup", label: `Needs a first touch · ${formatNumber(waiting)}` },
              { value: "unassigned", label: `No SDR/owner · ${formatNumber(pickup.unassigned)}` },
              { value: "demo", label: "No demo yet" },
            ]}
            value={view}
            onChange={(next) => {
              setView(next);
              setShown(PAGE);
            }}
          />
        }
      />
      {view !== "demo" ? (
        <p className="border-b border-line-subtle px-4 py-2 text-xs text-fg-muted">
          {formatNumber(pickup.unassigned)} unassigned · {formatNumber(pickup.waiting)} inside the {windowHours}-hour window ·{" "}
          <span className={pickup.overdue ? "font-medium text-danger" : ""}>{formatNumber(pickup.overdue)} past it</span>
        </p>
      ) : null}
      {leads.isLoading ? (
        <Skeleton className="m-4 h-32" />
      ) : leads.isError ? (
        <ErrorState title="These leads didn't load" action={<Button onClick={() => void leads.refetch()}>Try again</Button>} />
      ) : rows.length ? (
        <ul className="divide-y divide-line-subtle">
          {rows.slice(0, shown).map((lead) => (
            <li key={lead.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2 text-sm">
              <div className="min-w-0 flex-1 basis-48">
                <Link to={`/accounts/${lead.id}`} className="font-medium text-fg hover:underline">
                  {lead.name}
                </Link>
                {lead.shared ? (
                  <Tag color="blue" className="ml-1.5" title="Also in Accounts with its sourcing team; the owners here are its marketing AE and SDR.">
                    In Accounts
                  </Tag>
                ) : null}
                <p className="truncate text-xs text-fg-muted">
                  {lead.channel_label} · added {formatRelative(lead.added_at)}
                  {lead.sdr || lead.owner ? ` · ${[lead.sdr?.name, lead.owner?.name].filter(Boolean).join(" / ")}` : ""}
                </p>
              </div>
              <DealStage deal={lead.deal} won={lead.won} />
              {view !== "demo" ? <PickupState lead={lead} windowHours={windowHours} now={now} /> : <DemoState lead={lead} />}
              {team && lead.pickup === "unassigned" ? <AssignSdr lead={lead} team={team} onDone={refresh} /> : null}
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          title={view === "pickup" ? "Every lead has been touched" : view === "unassigned" ? "Every lead has an SDR or an owner" : "Every lead has reached a demo"}
          description={view === "pickup" ? "Nothing is waiting on sales in this range." : view === "unassigned" ? "Nobody is waiting for a hand-off in this range." : "Or none has been added in this range yet."}
        />
      )}
      {rows.length > shown ? (
        <div className="border-t border-line-subtle px-4 py-2">
          <Button size="sm" variant="ghost" onClick={() => setShown(shown + PAGE)}>
            Show {formatNumber(Math.min(PAGE, rows.length - shown))} more of {formatNumber(rows.length - shown)}
          </Button>
        </div>
      ) : null}
    </Card>
  );
}
