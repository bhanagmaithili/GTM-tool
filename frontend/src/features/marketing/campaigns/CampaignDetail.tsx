import { RefreshCw } from "lucide-react";

import { formatDate, formatMoney, formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, ErrorState, Skeleton, Tag, toast } from "@/shared/ui";
import { AD_STATUS, draftBlockers, mayConfirm, PLATFORMS } from "./campaigns";
import {
  type AdAction, type Campaign, useAdActions, useAdSwitches, useCampaign, useCampaignPieces, useCancelAdAction, useConfirmAdAction, useCreateAdDraft, useRefreshAdStatus,
} from "./campaignsApi";

const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through");

export function CampaignDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const campaign = useCampaign(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={campaign.data ? campaign.data.name : "Campaign"}>
      {campaign.isLoading ? <Skeleton className="h-64" /> : campaign.error || !campaign.data ? <ErrorState title="Couldn't open this campaign" /> : <Body campaign={campaign.data} />}
    </Dialog>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 text-sm">
      <dt className="text-fg-muted">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

function Body({ campaign }: { campaign: Campaign }) {
  const pieces = useCampaignPieces(campaign.id);
  const actions = useAdActions(campaign.id);
  const switches = useAdSwitches();
  const refresh = useRefreshAdStatus();
  const draft = useCreateAdDraft();
  const shown = campaign.ad_status ? AD_STATUS[campaign.ad_status] ?? { label: campaign.ad_status, color: "gray" as const } : null;
  const blockers = draftBlockers(campaign, pieces.data);
  const waiting = (actions.data?.items ?? []).filter((action) => action.kind === "budget_cap" && action.state === "requested");

  const doRefresh = async () => {
    try {
      await refresh.mutateAsync(campaign.id);
      toast.success("Status read from the platform");
    } catch (error) {
      say(error);
    }
  };
  const doDraft = async () => {
    try {
      await draft.mutateAsync(campaign.id);
      toast.success("Draft created on the platform. A person makes it live there.");
    } catch (error) {
      say(error);
    }
  };

  return (
    <div className="flex flex-col gap-5">
      <dl className="grid gap-3 sm:grid-cols-2">
        <Row label="Program">{campaign.program ?? "Not set"}</Row>
        <Row label="Platform and account">{campaign.ad_platform ? `${PLATFORMS[campaign.ad_platform] ?? campaign.ad_platform} · ${campaign.ad_account_id ?? "no account yet"}` : "Not set"}</Row>
        <Row label="Audience source">{campaign.audience_source ?? "Not set"}</Row>
        <Row label="Audience size">{campaign.audience_size != null ? formatNumber(campaign.audience_size) : "Not counted"}</Row>
        <Row label="Audience rule">{campaign.audience_rule ?? "Not written down"}</Row>
        <Row label="Budget cap">{campaign.budget_cap != null ? formatMoney(campaign.budget_cap, campaign.currency) : "No cap set"}</Row>
      </dl>

      <section aria-label="Platform status" className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface px-4 py-3">
        <span className="text-sm text-fg-muted">On the platform</span>
        {shown ? <Tag color={shown.color}>{shown.label}</Tag> : <span className="text-sm">Not read yet</span>}
        {campaign.ad_status_at ? <span className="text-xs text-fg-muted">as of {formatDate(campaign.ad_status_at)}</span> : null}
        <Button size="sm" className="ml-auto" loading={refresh.isPending} onClick={() => void doRefresh()} disabled={!campaign.ad_platform || !campaign.ad_account_id || !campaign.ad_external_id}>
          <RefreshCw /> Refresh status
        </Button>
      </section>

      <section aria-label="Ad copy" className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">
          Ad copy: {campaign.ad_copy_approved} of {campaign.ad_copy} approved
        </h3>
        {pieces.data && pieces.data.items.length > 0 ? (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface text-sm">
            {pieces.data.items.map((piece) => (
              <li key={piece.piece_id} className="flex flex-wrap items-center gap-2 px-4 py-2">
                <span className="font-medium">{piece.title}</span>
                <Tag color={piece.status === "approved" || piece.status === "posted" ? "green" : "amber"}>{piece.status.replace("_", " ")}</Tag>
                {piece.owner && piece.status !== "approved" && piece.status !== "posted" ? <span className="text-fg-muted">waiting on {piece.owner.name}</span> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-muted">No Ad copy linked yet.</p>
        )}
      </section>

      <section aria-label="Create as draft" className="flex flex-col gap-2">
        {switches.data?.create_draft ? (
          <>
            <Button variant="primary" className="self-start" loading={draft.isPending} disabled={blockers.length > 0} onClick={() => void doDraft()}>
              Create as draft
            </Button>
            {blockers.length > 0 ? (
              <ul className="list-disc pl-5 text-sm text-fg-muted">
                {blockers.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-fg-muted">This makes a draft only. A person makes it live on the platform.</p>
            )}
          </>
        ) : (
          <p className="text-sm text-fg-muted">Creating drafts on the platform is switched off.</p>
        )}
      </section>

      {waiting.length > 0 ? (
        <section aria-label="Budget changes waiting" className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Budget changes waiting for a person</h3>
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface text-sm">
            {waiting.map((action) => (
              <Waiting key={action.id} action={action} currency={campaign.currency} budgetWrite={Boolean(switches.data?.budget_write)} />
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function Waiting({ action, currency, budgetWrite }: { action: AdAction; currency: string; budgetWrite: boolean }) {
  const { data: me } = useMe();
  const confirm = useConfirmAdAction();
  const cancel = useCancelAdAction();
  const may = mayConfirm(action, me?.id, Boolean(me?.is_admin) && !me?.view_only);
  const run = async (which: typeof confirm, done: string) => {
    try {
      await which.mutateAsync(action.id);
      toast.success(done);
    } catch (error) {
      say(error);
    }
  };
  return (
    <li className="flex flex-wrap items-center gap-2 px-4 py-2">
      <span>
        New cap {action.new_cap != null ? formatMoney(action.new_cap, currency) : "not set"}, asked by {action.requested_by?.name ?? "someone"}
      </span>
      <span className="ml-auto flex items-center gap-2">
        {may ? (
          <Button size="sm" variant="primary" loading={confirm.isPending} disabled={!budgetWrite} title={budgetWrite ? undefined : "Writing budgets to the platform is switched off."} onClick={() => void run(confirm, "Written to the platform")}>
            Confirm
          </Button>
        ) : (
          <span className="text-xs text-fg-muted">Waiting for someone other than {action.requested_by?.name ?? "the person who asked"}</span>
        )}
        <Button size="sm" loading={cancel.isPending} onClick={() => void run(cancel, "Dropped")}>
          Drop
        </Button>
      </span>
    </li>
  );
}
