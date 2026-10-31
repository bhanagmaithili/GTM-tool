import { useQueryClient } from "@tanstack/react-query";
import { Radar, ArrowLeft, BrainCircuit, ChevronRight, Combine, Copy, ExternalLink, Flag, ListPlus, MoreHorizontal, Pause, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { AccountDetail, AccountOptions } from "@/shared/api/generated/model";
import { getListEnrichmentRunsQueryKey, useEnrichAccount } from "@/shared/api/generated/prospecting/prospecting";
import { isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Avatar, Button, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Tag, toast } from "@/shared/ui";
import { useCheckIntent } from "@/features/intent/useCheckIntent";
import { useChannelLabel } from "@/features/marketing/useChannels";
import { AskZippy } from "@/features/zippy/AskZippy";
import { PauseCampaignDialog } from "@/features/outreach/PauseDialogs";
import type { AccountDialog } from "./AccountDialogs";
import { dispositionColor, labelFor, laneColor, statusColor, tierColor } from "./labels";

interface Props {
  account: AccountDetail;
  options: AccountOptions | undefined;
  canEdit: boolean;
  canMerge: boolean;
  canDelete: boolean;
  backTo: string;
  onChangeStatus: () => void;
  onEditAll: () => void;
  onResearch: () => void;
  onDialog: (dialog: AccountDialog) => void;
}

/** Who the account is, how well it fits, where it stands, and what you can do with it. */
export function AccountHeader({ account, options, canEdit, canMerge, canDelete, backTo, onChangeStatus, onEditAll, onResearch, onDialog }: Props) {
  const [pausingAll, setPausingAll] = useState(false);
  const checking = useCheckIntent();
  const queryClient = useQueryClient();
  const enrich = useEnrichAccount({
    mutation: {
      onSuccess: () => {
        toast.success("Enriching this account", { description: "New values appear here in a few seconds." });
        void queryClient.invalidateQueries({ queryKey: getListEnrichmentRunsQueryKey(account.id) });
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't start enrichment"),
    },
  });
  const status = labelFor(options?.statuses, account.account_status);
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
          <h1 className="text-xl font-semibold tracking-tight text-fg">{account.name}</h1>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm text-fg-muted">
            {account.domain_unresolved ? (
              <span className="text-warning">No real domain yet</span>
            ) : (
              <a href={`https://${account.domain}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-fg hover:underline">
                {account.domain} <ExternalLink className="size-3" />
              </a>
            )}
            <span aria-hidden>·</span>
            <span>
              Added {formatDate(account.created_at)}
              {account.created_by_name ? ` by ${account.created_by_name}` : ""}
            </span>
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {account.icp_tier ? (
              <Tag color={tierColor(account.icp_tier)}>
                {labelFor(options?.tiers, account.icp_tier)}
                {account.icp_score !== null ? ` · ICP ${account.icp_score}` : ""}
              </Tag>
            ) : (
              <Tag>Not scored</Tag>
            )}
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
            {account.disposition ? <Tag color={dispositionColor(account.disposition)}>{labelFor(options?.dispositions, account.disposition)}</Tag> : null}
            {account.priority_tag ? <Tag color="purple">{account.priority_tag}</Tag> : null}
            {account.recommended_outreach_lane ? (
              <Tag color={laneColor(account.recommended_outreach_lane)}>{labelFor(options?.lanes, account.recommended_outreach_lane)}</Tag>
            ) : null}
            {account.lead_origin === "marketing" ? (
              <Tag color="green">Marketing{account.marketing_channel ? ` · ${channelName(account.marketing_channel)}` : ""}</Tag>
            ) : account.shared ? (
              <Tag color="green">Also in Marketing Inbound</Tag>
            ) : null}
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
                  <MenuItem onSelect={onResearch}>
                    <BrainCircuit /> Research with AI (free)
                  </MenuItem>
                  <MenuItem disabled={enrich.isPending} onSelect={() => enrich.mutate({ accountId: account.id })}>
                    <RefreshCw /> Enrich from Apollo (1 credit)
                  </MenuItem>
                  <MenuItem onSelect={() => setPausingAll(true)}>
                    <Pause /> Pause all campaigns
                  </MenuItem>
                  <MenuItem onSelect={() => onDialog("sequence")}>
                    <ListPlus /> Add everyone to a sequence
                  </MenuItem>
                  <MenuSeparator />
                </>
              ) : null}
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
      {pausingAll ? <PauseCampaignDialog target={{ companyId: account.id, name: account.name }} onClose={() => setPausingAll(false)} onDone={() => setPausingAll(false)} /> : null}
    </header>
  );
}
