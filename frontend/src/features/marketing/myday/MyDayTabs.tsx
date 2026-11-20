import { Inbox, Sun } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { TaskDetailSheet } from "@/features/tasks/TaskDetailSheet";
import { useTaskActions } from "@/features/tasks/useTaskActions";
import { useTaskWork } from "@/features/tasks/useTaskWork";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { isAdminRole } from "@/shared/session/roles";
import { Button, IconMark, Page, PageHeader } from "@/shared/ui";
import { ThemeBlock } from "./ThemeBlock";
import { MarketingMyDayList } from "./MarketingMyDayList";
import { DoneList } from "./DoneList";
import { DecideBlock, withDecisionGuard } from "./DecideBlock";
import { useMarketingDetails, useMarketingTitle } from "./useMarketingDetails";
import { canSeeTeam, parseTab } from "./tabs";
import { TeamTable } from "./TeamTable";

const FIVE_MINUTES = 5 * 60_000;

/** The Marketing My day route. Its tab strip (My day | Upcoming | Done | Team for leaders) is the hub strip in hubs.ts; the tab and an open task live in the URL, so a link lands on them. */
export function MyDayTabs() {
  const [params, setParams] = useSearchParams();
  const { data: me } = useMe();
  const leader = canSeeTeam(me?.role, isAdminRole(me?.role));
  const tab = parseTab(params.get("tab"), leader);
  const taskId = params.get("task");
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const actions = useTaskActions();
  const guarded = withDecisionGuard(actions);
  const work = useTaskWork();
  const details = useMarketingDetails(taskId);
  const title = useMarketingTitle(taskId);
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const setParam = (key: string, value: string | null) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Sun />
          </IconMark>
        }
        title="My day"
        description="Everything on your plate in one list: what is due, what is coming, what is done."
        actions={
          <Button asChild size="sm" variant="secondary">
            <Link to="/marketing/inbound">
              <Inbox /> Marketing inbound
            </Link>
          </Button>
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {tab === "done" ? <DoneList /> : tab === "team" ? <TeamTable /> : <MarketingMyDayList tab={tab} />}
      </div>
      {taskId ? <TaskDetailSheet taskId={taskId} team={team} actions={guarded} extraBlocks={(task) => (
        <>
          <ThemeBlock taskId={task.id} />
          <DecideBlock taskId={task.id} />
        </>
      )} detailsText={() => details} titleText={() => title} onClose={() => setParam("task", null)} onCall={work.callTask} onTouch={work.touchTask} morningHour={morningHour} /> : null}
    </Page>
  );
}

export default MyDayTabs;
