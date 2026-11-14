import { useGetAttainment, useMyScorecard, usePersonScorecard } from "@/shared/api/generated/plan/plan";
import { useGetDayReview, useGetDealCycleCount, useGetMyDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { useGetMyIntentAlerts } from "@/shared/api/generated/intent/intent";
import { useGetMarketingSummary } from "@/shared/api/generated/marketing/marketing";
import { useListOlderAccounts } from "@/shared/api/generated/migration/migration";
import { useGetMyDay, useGetNoCampaign } from "@/shared/api/generated/my-day/my-day";
import { useGetDeliveries, useGetReviewCount, useListPausesToReview } from "@/shared/api/generated/outreach/outreach";
import { useGetTeamMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import type { LibraryPage, TeamMailboxes, TrainingReport } from "@/shared/api/generated/model";
import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { useGetSalesLibrary } from "@/shared/api/generated/sales-library/sales-library";
import { useGetSourcingBacklogOverview, useGetSourcingOverview, useListSourcingQueue } from "@/shared/api/generated/sourcing/sourcing";
import { useGetTrainingReport } from "@/shared/api/generated/training/training";
import { useMe } from "@/shared/session/me";
import { DAY, dayPersona, showsReviewerRows } from "./roleConfig";
import type { ReviewerCounts, ToFix } from "./queue/types";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const TWO_MINUTES = 2 * 60_000;
const FIVE_MINUTES = 5 * 60_000;

const SELLERS = new Set(["ae", "sdr", "sales_head"]);

/** What a reviewer keeps tidy for the team, when any of it needs tidying. */
function toFixFor(library: LibraryPage | undefined, training: TrainingReport | undefined, mailboxes: TeamMailboxes | undefined): ToFix[] {
  const out: ToFix[] = [];
  const broken = (library?.broken.length ?? 0) + (library?.broken_proof.length ?? 0);
  if (broken) out.push({ key: "library", title: `Sales Library · ${broken} broken ${broken === 1 ? "link" : "links"}`, subtitle: "Agents leave these out until they're fixed", to: "/settings/sales-library", action: "Fix" });
  const behind = (training?.users ?? []).filter((user) => SELLERS.has(user.role) && user.outstanding.length).length;
  if (behind) out.push({ key: "training", title: `Training · ${behind} ${behind === 1 ? "rep has" : "reps have"} training to finish`, to: "/settings/training", action: "Open" });
  const noGmail = (mailboxes?.people ?? []).filter((person) => SELLERS.has(person.role) && person.state === "none");
  if (noGmail.length) out.push({ key: "gmail", title: `${noGmail.length} ${noGmail.length === 1 ? "rep hasn't" : "reps haven't"} connected Gmail`, subtitle: noGmail.slice(0, 3).map((person) => person.name).join(" · ") + (noGmail.length > 3 ? ` · +${noGmail.length - 3}` : ""), to: "/settings/team", action: "Open" });
  return out;
}

/** Asks only for what this person's day can show. */
export function useDayData(person: string | null, viewedRole: string | null | undefined) {
  const { data: me } = useMe();
  // Admins hold every permission, so for them only one given to them personally says they review.
  const holds = (capability: string) => Boolean(me && (me.is_admin ? me.personal_capabilities?.includes(capability) : me.capabilities.includes(capability)));
  const canSales = holds("review_sales_sourcing");
  const canPartner = holds("review_partner_sourcing");
  const isMe = !person || person === me?.id;
  const day = useGetMyDay({ tz: TZ, ...(person && !isMe ? { person } : {}) }, { query: { enabled: Boolean(me), refetchInterval: TWO_MINUTES } });

  // Whose day it is decides what it shows; only your own has your drafts and alerts.
  const persona = dayPersona(isMe ? me?.role : viewedRole);
  const config = DAY[persona];
  const mine = isMe && Boolean(me);
  const sells = mine && config.sells;
  const reviewer = showsReviewerRows(persona, mine, canSales, canPartner);

  const cycle = useGetMyDealCycle({ query: { enabled: sells, refetchInterval: TWO_MINUTES } });
  const alerts = useGetMyIntentAlerts({ query: { enabled: sells, refetchInterval: FIVE_MINUTES } });
  const campaign = useGetReviewCount({ tz: TZ }, { query: { enabled: mine, refetchInterval: 60_000 } });
  const deal = useGetDealCycleCount({ query: { enabled: mine, refetchInterval: 60_000 } });
  const seesTeam = mine && (config.team || reviewer);
  const dayReview = useGetDayReview({ query: { enabled: seesTeam, refetchInterval: TWO_MINUTES, retry: false } });
  const attainment = useGetAttainment({ offset: 0 }, { query: { enabled: seesTeam, staleTime: FIVE_MINUTES, retry: false } });
  const inbound = useGetMarketingSummary({ days: 30 }, { query: { enabled: mine && config.inbound !== null, staleTime: FIVE_MINUTES, retry: false } });

  const noCampaign = useGetNoCampaign({ query: { enabled: sells, refetchInterval: FIVE_MINUTES, retry: false } });
  const deliveries = useGetDeliveries({ tz: TZ, state: "needs_you" }, { query: { enabled: sells, refetchInterval: TWO_MINUTES, retry: false } });
  const myCard = useMyScorecard(undefined, { query: { enabled: mine && config.sells, staleTime: FIVE_MINUTES, retry: false } });
  const theirCard = usePersonScorecard(person ?? "", undefined, { query: { enabled: Boolean(person) && !isMe, staleTime: FIVE_MINUTES, retry: false } });

  const sourcing = reviewer && canSales;
  const salesOverview = useGetSourcingOverview({ section: "sales" }, { query: { enabled: sourcing, refetchInterval: TWO_MINUTES } });
  const partnerOverview = useGetSourcingOverview({ section: "partner" }, { query: { enabled: reviewer && canPartner, refetchInterval: TWO_MINUTES } });
  const backlog = useGetSourcingBacklogOverview({ section: "sales" }, { query: { enabled: sourcing, refetchInterval: TWO_MINUTES } });
  const agency = useListSourcingQueue({ section: "sales", status: ["agency_review"], limit: 100 }, { query: { enabled: sourcing, staleTime: 60_000 } });
  const toReview = useListProspects({ prospect_status: ["pending_review"], limit: 1 }, { query: { enabled: reviewer || (mine && (persona === "sdr" || persona === "ae")), staleTime: 60_000 } });
  const library = useGetSalesLibrary({ query: { enabled: reviewer, staleTime: FIVE_MINUTES, retry: false } });
  const training = useGetTrainingReport({ query: { enabled: reviewer, staleTime: FIVE_MINUTES, retry: false } });
  const mailboxes = useGetTeamMailboxes({ query: { enabled: reviewer, staleTime: FIVE_MINUTES, retry: false } });
  const older = useListOlderAccounts({ query: { enabled: sourcing, staleTime: 60_000 } });
  const pauses = useListPausesToReview({ query: { enabled: reviewer && Boolean(me?.is_admin && !me.impersonated_by), staleTime: 60_000 } });

  const motions = salesOverview.data?.motions ?? [];
  const reviewerCounts: ReviewerCounts | undefined = reviewer
    ? {
        research: sourcing
          ? {
              total: motions.reduce((sum, motion) => sum + motion.pending_review + motion.resubmitted, 0),
              motions: motions.filter((motion) => motion.pending_review).map((motion) => ({ motion: motion.motion, pending: motion.pending_review })),
              resubmitted: motions.reduce((sum, motion) => sum + motion.resubmitted, 0),
            }
          : undefined,
        partner: partnerOverview.data?.motions.reduce((sum, motion) => sum + motion.pending_review + motion.resubmitted, 0),
        backlog: backlog.data ? { unassigned: backlog.data.unassigned, thin: backlog.data.thin_accounts?.length ?? 0 } : undefined,
        agency: agency.data?.total,
        agencyComments: agency.data?.items.filter((row) => row.comments).length,
        older: older.data?.items.length,
        pauses: pauses.data?.length,
        toFix: toFixFor(library.data, training.data, mailboxes.data),
      }
    : undefined;

  return {
    me,
    person,
    isMe,
    persona,
    config,
    reviewer,
    day,
    cycle: cycle.data,
    alerts: alerts.data,
    review: mine ? { campaign: campaign.data?.count ?? 0, deal: deal.data?.count ?? 0, hand: campaign.data?.hand_touches ?? 0 } : undefined,
    needsYou: sells ? deliveries.data?.items : undefined,
    fitAccounts: sells ? deliveries.data?.fit_accounts : undefined,
    noCampaign: sells ? noCampaign.data : undefined,
    dayReview: dayReview.data,
    attainment: attainment.data,
    inbound: inbound.data,
    scorecard: isMe ? myCard.data : theirCard.data,
    reviewerCounts,
    motions,
    seesTeam,
    prospectsToReview: toReview.data ? { count: toReview.data.total, mine: !reviewer } : undefined,
  };
}

export type DayData = ReturnType<typeof useDayData>;
