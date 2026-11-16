import { CalendarClock, Radar, ArrowLeft, ChevronRight, Combine, Copy, ExternalLink, Flag, Handshake, History, ListPlus, MoreHorizontal, Pause, Pencil, Trash2, Undo2, UserPlus } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { AccountDetail, AccountOptions } from "@/shared/api/generated/model";
import { getGetAccountReviewLaterQueryKey, useBringAccountBack, useGetAccountReviewLater } from "@/shared/api/generated/accounts/accounts";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { routeFromMarketing } from "@/shared/api/generated/partner-accounts/partner-accounts";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { NewDealDialog } from "@/features/deals/NewDealDialog";
import { ZippyMark } from "@/features/zippy/ZippyMark";
import { Avatar, Button, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Person, Tag, Tooltip, toast } from "@/shared/ui";
import { useCheckIntent } from "@/features/intent/useCheckIntent";
import { useChannelLabel } from "@/features/marketing/useChannels";
import { AskZippy } from "@/features/zippy/AskZippy";
import { TagsRow } from "@/features/tags/TagsRow";
import { PauseCampaignDialog } from "@/features/outreach/PauseDialogs";
import type { AccountDialog } from "./AccountDialogs";
import { labelFor, statusColor } from "./labels";
import { canChangeMotion } from "./access";
import { MotionTag } from "./MotionTag";
import { ReviewLaterDialog } from "./ReviewLaterDialog";

interface Props {
  account: AccountDetail;
  options: AccountOptions | undefined;
  canEdit: boolean;
  canMerge: boolean;
  canDelete: boolean;
  backTo: string;
  onChangeStatus: () => void;
  onEditAll: () => void;
  onHistory: () => void;
  onDialog: (dialog: AccountDialog) => void;
}

/** Who the account is, how well it fits, where it stands, and what you can do with it. */
export function AccountHeader({ account, options, canEdit, canMerge, canDelete, backTo, onChangeStatus, onEditAll, onHistory, onDialog }: Props) {
  const [pausingAll, setPausingAll] = useState(false);
  const [settingAside, setSettingAside] = useState(false);
  const queryClient = useQueryClient();
  const later = useGetAccountReviewLater(account.id).data;
  const bringBack = useBringAccountBack({
    mutation: {
      onSuccess: () => {
        toast.success("It's no longer set aside");
        void queryClient.invalidateQueries({ queryKey: getGetAccountReviewLaterQueryKey(account.id) });
      },
      onError: () => toast.error("It's still set aside"),
    },
  });
  const checking = useCheckIntent();
  const status = labelFor(options?.statuses, account.account_status);
  const facts = [account.industry, account.employee_count !== null ? `${formatNumber(account.employee_count)} employees` : null, account.headquarters, account.sourcing_tier ? `Tier ${account.sourcing_tier} (Sourcing 1)` : null].filter(Boolean).join(" · ");
  const [dealOpen, setDealOpen] = useState(false);
  const { data: me } = useMe();
  const { data: dealOptions } = useGetDealOptions({ query: { staleTime: 5 * 60_000, enabled: dealOpen } });
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000, enabled: dealOpen } });
  const channelName = useChannelLabel(account.lead_origin === "marketing");

  return (
    <header className="border-b border-line px-4 pt-3 pb-4 md:px-6">
      <nav aria-label="Breadcrumb" className="mb-3 flex min-w-0 items-center gap-1 text-sm text-fg-muted">
        <Link to={backTo} className="inline-flex items-center gap-1 rounded hover:text-fg">
          <ArrowLeft className="size-3.5" /> Accounts
        </Link>
        <ChevronRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
        <span className="truncate text-fg">{account.name}</span>
      </nav>

      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <Avatar name={account.name} shape="square" size="xl" />
        {/* The basis makes the actions wrap below the name on phones instead of squeezing it. */}
        <div className="min-w-0 flex-1 basis-56">
          <h1 className="flex flex-wrap items-baseline gap-x-2 text-xl font-semibold tracking-tight text-fg">
            {account.name}
            {account.domain_unresolved ? (
              <span className="text-sm font-normal text-warning">No real domain yet</span>
            ) : (
              <a href={`https://${account.domain}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm font-normal text-fg-muted hover:text-fg hover:underline">
                {account.domain} <ExternalLink className="size-3" />
              </a>
            )}
          </h1>
          {facts ? <p className="mt-0.5 truncate text-sm text-fg-muted">{facts}</p> : null}
          <TagsRow accountId={account.id} />
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {canEdit ? (
              <button type="button" onClick={onChangeStatus} className="rounded-[5px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Change status">
                <Tag color={account.account_status ? statusColor(account.account_status) : "gray"} dot className="cursor-pointer hover:opacity-80">
                  {status ?? "Set status"}
                </Tag>
              </button>
            ) : status ? (
              <Tag color={statusColor(account.account_status)} dot>
                {status}
              </Tag>
            ) : null}
            <MotionTag account={account} options={options} canChange={canChangeMotion(me, account)} />
            {account.abm_tier === "tier_1" ? (
              <Tooltip content="On the ABM hunt list. Marketing sets this; it is read only here.">
                <span>
                  <Tag color="purple">Tier 1 hunt list</Tag>
                </span>
              </Tooltip>
            ) : null}
            {account.is_customer && account.account_status !== "customer" ? (
              <Tooltip content="A deal here is at Closed Won. Nothing starts prospecting or a campaign here on its own.">
                <span>
                  <Tag color="green">Customer</Tag>
                </span>
              </Tooltip>
            ) : null}
            {later ? (
              <Tooltip content={`Set aside${later.by ? ` by ${later.by.name}` : ""}: out of prospecting and sourcing until then${later.note ? `. "${later.note}"` : ""}`}>
                <span>
                  <Tag color="amber">Review later · {formatDay(later.on)}</Tag>
                </span>
              </Tooltip>
            ) : null}
            {account.agent_intent_score !== null ? (
              <Tooltip content={`Intent 1: ${account.agent_intent_score}/10${account.agent_intent_trend ? ` · ${account.agent_intent_trend}` : ""}${account.high_intent_title ? ` · ${account.high_intent_title}` : ""}`}>
                <span>
                  <Tag color={account.agent_intent_score >= 6 ? "blue" : "gray"}>
                    <span className="inline-flex items-center gap-1">
                      {account.high_intent_title ? <ZippyMark className="size-3" /> : null}
                      {account.agent_intent_score >= 6 ? "High intent" : "Low intent"}
                    </span>
                  </Tag>
                </span>
              </Tooltip>
            ) : null}
            {account.is_customer ? null : account.lead_origin === "marketing" ? (
              <Tag color="green">Marketing{account.marketing_channel ? ` · ${channelName(account.marketing_channel)}` : ""}</Tag>
            ) : account.shared ? (
              <Tag color="green">Also in Marketing Inbound</Tag>
            ) : null}
            <span className="ml-1 inline-flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
              <span className="inline-flex items-center gap-1">
                AE <Person name={account.owner?.name} />
              </span>
              <span className="inline-flex items-center gap-1">
                SDR <Person name={account.sdr?.name} />
              </span>
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <AskZippy page={{ type: "account", id: account.id, label: account.name }} />
          {canEdit ? (
            <Button size="sm" onClick={onChangeStatus}>
              <Flag /> Change status
            </Button>
          ) : null}
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="secondary" aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem disabled={checking.busy} onSelect={() => void checking.check({ account_id: account.id })}>
                <Radar /> Check intent now
              </MenuItem>
              {canEdit ? (
                <>
                  <MenuItem onSelect={onEditAll}>
                    <Pencil /> Edit all fields
                  </MenuItem>
                  <MenuItem onSelect={() => onDialog("sequence")}>
                    <ListPlus /> Add everyone to a sequence
                  </MenuItem>
                  <MenuItem onSelect={() => setPausingAll(true)}>
                    <Pause /> Pause all campaigns
                  </MenuItem>
                  <MenuItem onSelect={() => onDialog("more_contacts")}>
                    <UserPlus /> Retry prospecting (uses credits)
                  </MenuItem>
                  <MenuItem onSelect={() => setDealOpen(true)}>
                    <Handshake /> Create deal
                  </MenuItem>
                  <MenuItem onSelect={() => setSettingAside(true)}>
                    <CalendarClock /> {later ? "Change review date" : "Review later"}
                  </MenuItem>
                  {later ? (
                    <MenuItem disabled={bringBack.isPending} onSelect={() => bringBack.mutate({ accountId: account.id })}>
                      <Undo2 /> Bring back now
                    </MenuItem>
                  ) : null}
                  <MenuSeparator />
                </>
              ) : null}
              {/* Avinash sees a Marketing Inbound lead is a partner (Rakesh, 3 Nov): it goes to the partner backlog, Sales untouched. */}
              {(account.lead_origin === "marketing" || account.shared) && me?.capabilities?.includes("partner_workspace") ? (
                <>
                  <MenuItem data-tour="route-marketing-to-partnerships" onSelect={() => void routeFromMarketing({ company_id: account.id }).then((result) => toast.success(result.message)).catch(() => toast.error("Couldn't route that"))}>
                    <Handshake /> Route to Partnerships
                  </MenuItem>
                  <MenuSeparator />
                </>
              ) : null}
              <MenuItem onSelect={onHistory}>
                <History /> Change history
              </MenuItem>
              <MenuItem
                onSelect={() =>
                  void navigator.clipboard.writeText(window.location.href.split("?")[0]).then(() => toast.success("Link copied"))
                }
              >
                <Copy /> Copy link
              </MenuItem>
              {canMerge || canDelete ? <MenuSeparator /> : null}
              {canMerge ? (
                <MenuItem onSelect={() => onDialog("merge")}>
                  <Combine /> Merge a duplicate into this
                </MenuItem>
              ) : null}
              {canDelete ? (
                <MenuItem onSelect={() => onDialog("delete")} className="text-danger">
                  <Trash2 /> Delete account
                </MenuItem>
              ) : null}
            </MenuContent>
          </Menu>
        </div>
      </div>
      {dealOpen ? <NewDealDialog open onOpenChange={setDealOpen} options={dealOptions} team={team} me={me} account={{ id: account.id, name: account.name }} /> : null}
      {settingAside ? <ReviewLaterDialog account={account} current={later?.on} onClose={() => setSettingAside(false)} /> : null}
      {pausingAll ? <PauseCampaignDialog target={{ companyId: account.id, name: account.name }} onClose={() => setPausingAll(false)} onDone={() => setPausingAll(false)} /> : null}
    </header>
  );
}
