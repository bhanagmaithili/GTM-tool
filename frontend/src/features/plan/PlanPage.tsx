import { Target } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";

import { useGetPlan, useMyScorecard, usePersonScorecard } from "@/shared/api/generated/plan/plan";
import { useMe } from "@/shared/session/me";
import { Button, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { ScorecardView } from "./ScorecardView";
import { TeamPlan } from "./TeamPlan";

const FIVE_MINUTES = 5 * 60_000;

/** The sales plan as the CRM measures it: your scorecard, and for the Head of Sales and admins, the whole team. */
export function PlanPage({ view }: { view: "mine" | "team" | "person" }) {
  const navigate = useNavigate();
  const { id = "" } = useParams();
  const { data: me } = useMe();
  const manager = Boolean(me && (me.is_admin || me.capabilities.includes("view_team_scorecards")));
  const plan = useGetPlan({ query: { staleTime: FIVE_MINUTES } });
  const mine = useMyScorecard(undefined, { query: { enabled: view === "mine" } });
  const person = usePersonScorecard(id, undefined, { query: { enabled: view === "person" && Boolean(id) } });
  const card = view === "person" ? person : mine;

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Target />
          </IconMark>
        }
        title={view === "team" ? "Team plan" : view === "person" ? (person.data?.person.name ?? "Plan") : "My plan"}
        description="Points and attainment as the CRM counts them for the sales compensation plan. Finance works out pay."
        actions={
          manager ? (
            <Segmented
              label="Whose plan"
              options={[
                { value: "mine", label: "Mine" },
                { value: "team", label: "Team" },
              ]}
              value={view === "mine" ? "mine" : "team"}
              onChange={(next) => navigate(next === "team" ? "/plan/team" : "/plan")}
            />
          ) : undefined
        }
      />
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-5 md:px-6">
        {view === "team" ? (
          manager ? (
            <TeamPlan settings={plan.data?.settings} />
          ) : (
            <ErrorState title="Only admins and the Head of Sales see the team plan" />
          )
        ) : card.isLoading ? (
          <div className="flex flex-col gap-4">
            <Skeleton className="h-40" />
            <Skeleton className="h-56" />
          </div>
        ) : card.error || !card.data ? (
          <ErrorState title="Couldn't load the scorecard" action={<Button onClick={() => void card.refetch()}>Try again</Button>} />
        ) : (
          <ScorecardView scorecard={card.data} settings={plan.data?.settings} self={view === "mine"} canEdit={Boolean(plan.data?.can_edit)} />
        )}
      </div>
    </Page>
  );
}

export default PlanPage;
