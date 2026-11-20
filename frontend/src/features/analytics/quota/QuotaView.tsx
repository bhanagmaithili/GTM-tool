import { Target } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { useGetPlan, useMyScorecard, useMyWeek, usePersonScorecard, useTeamPlan, useTeamWeek } from "@/shared/api/generated/plan/plan";
import type { Scorecard } from "@/shared/api/generated/model";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Segmented, Tag } from "@/shared/ui";
import type { ActivityRowsKind } from "@/shared/api/generated/model";
import { AeQuota } from "./AeQuota";
import { StillLoading } from "../StillLoading";
import { QuotaActivityList } from "./QuotaActivityList";
import { SdrQuota } from "./SdrQuota";
import { TeamQuota } from "./TeamQuota";
import { TeamWeek, WeekStrip } from "./WeekMeetings";

type Period = "month" | "quarter";

function CardView({ card, self, canEdit }: { card: Scorecard; self: boolean; canEdit: boolean }) {
  const plan = useGetPlan({ query: { staleTime: 5 * 60_000 } });
  const settings = plan.data?.settings;
  if (card.sdr) return <SdrQuota card={card.sdr} bands={settings?.sdr?.bands ?? [20, 70, 100]} gateLine={settings?.sdr?.activity_gate ?? 80} userId={card.person.id} />;
  if (card.ae) return <AeQuota card={card.ae} gateLine={settings?.ae?.activity_gate ?? 80} userId={card.person.id} />;
  return (
    <EmptyState
      icon={Target}
      title={self ? "You're not on the sales plan" : `${card.person.name} isn't on the sales plan`}
      description="The plan measures SDRs on points and AEs on first-year ACV. The Head of Sales chooses who it covers in Settings."
      action={
        canEdit ? (
          <Button asChild>
            <Link to="/settings/plan">Open plan settings</Link>
          </Button>
        ) : null
      }
    />
  );
}

/**
 * The first thing in Sales analytics: how you're doing against quota, closures and activity side by side. SDRs open on the
 * month and AEs on the quarter, with a switch; the Head of Sales and admins see the team and can open anyone.
 */
export function QuotaView() {
  const { data: me } = useMe();
  const [params, setParams] = useSearchParams();
  const manager = Boolean(me && (me.is_admin || me.capabilities?.includes("view_team_scorecards")));
  const asked = params.get("period") === "quarter" ? "quarter" : params.get("period") === "month" ? "month" : undefined;
  const personId = manager ? params.get("person") : null;
  const plan = useGetPlan({ query: { staleTime: 5 * 60_000 } });
  const mine = useMyScorecard({ period: asked }, { query: { enabled: !manager || Boolean(me) } });
  const person = usePersonScorecard(personId ?? "", { period: asked }, { query: { enabled: Boolean(personId) } });
  const team = useTeamPlan({ period: asked ?? "month" }, { query: { enabled: manager && !personId, refetchInterval: 5 * 60_000 } });

  const myWeek = useMyWeek(undefined, { query: { enabled: !manager || Boolean(me), staleTime: 60_000 } });
  const teamWeek = useTeamWeek(undefined, { query: { enabled: manager && !personId, staleTime: 60_000 } });

  const setPeriod = (next: Period) => {
    const copy = new URLSearchParams(params);
    copy.set("period", next);
    setParams(copy, { replace: true });
  };
  const own = mine.data;
  const shown = personId ? person.data : own;
  const current: Period = asked ?? shown?.ae?.period ?? shown?.sdr?.period ?? "month";
  const search = new URLSearchParams(params);
  search.delete("person");
  const teamView = manager && !personId;
  const listKind = (["dials", "touches", "emails", "linkedin", "responded"] as const).find((kind) => kind === params.get("list")) as ActivityRowsKind | undefined;
  const listUser = params.get("person") || me?.id;
  if (listKind && listUser) {
    const back = new URLSearchParams(params);
    back.delete("list");
    const whose = (personId ? person.data : own)?.person.name;
    const card = (personId ? person.data : own);
    const label = current === "quarter" ? (card?.sdr?.quarter_label ?? card?.ae?.quarter_label) : (card?.sdr?.month_label ?? card?.ae?.month_label);
    return (
      <section aria-label="Quota list" className="flex flex-col gap-4">
        <div>
          <Button asChild size="sm" variant="ghost">
            <Link to={`/sales-analytics/quota${back.toString() ? `?${back.toString()}` : ""}`}>Back to the quota</Link>
          </Button>
        </div>
        <QuotaActivityList userId={listUser} kind={listKind} period={current} name={whose} periodLabel={label} />
      </section>
    );
  }

  const loading = teamView ? team.isLoading : personId ? person.isLoading : mine.isLoading;
  const failed = teamView ? team.error || !team.data : personId ? person.error || !person.data : mine.error || !mine.data;
  const retry = () => void (teamView ? team.refetch() : personId ? person.refetch() : mine.refetch());

  return (
    <section aria-label="Quota" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-fg">
          {personId && shown ? shown.person.name : teamView ? "Team" : "Your quota"}
          {shown?.start_date_needed ? <Tag color="amber">Start date needed</Tag> : null}
        </h2>
        <div className="flex items-center gap-2">
          {personId ? (
            <Button asChild size="sm" variant="ghost">
              <Link to={`/sales-analytics/quota${search.toString() ? `?${search.toString()}` : ""}`}>Back to the team</Link>
            </Button>
          ) : null}
          <Segmented
            label="Period"
            options={[
              { value: "month", label: "Month" },
              { value: "quarter", label: "Quarter" },
            ]}
            value={current}
            onChange={setPeriod}
          />
        </div>
      </div>
      {loading ? (
        <StillLoading className="h-72" onRetry={retry} />
      ) : failed ? (
        <ErrorState title="Couldn't load the quota view" action={<Button onClick={retry}>Try again</Button>} />
      ) : teamView && team.data ? (
        <>
          {teamWeek.data ? <TeamWeek team={teamWeek.data} /> : null}
          <TeamQuota team={team.data} settings={plan.data?.settings} search={search.toString()} canEdit={Boolean(plan.data?.can_edit)} />
          {own?.plan_role ? (
            <div className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold text-fg">Your own numbers</h3>
              {myWeek.data ? <WeekStrip line={myWeek.data} /> : null}
              <CardView card={own} self canEdit={Boolean(plan.data?.can_edit)} />
            </div>
          ) : null}
        </>
      ) : shown ? (
        <>
          {!personId && myWeek.data ? <WeekStrip line={myWeek.data} /> : null}
          <CardView card={shown} self={!personId} canEdit={Boolean(plan.data?.can_edit)} />
        </>
      ) : null}
    </section>
  );
}
