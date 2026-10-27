import { BookOpen } from "lucide-react";
import { useState } from "react";

import { Button, Dialog } from "@/shared/ui";

const SECTIONS: { title: string; items: [string, string][] }[] = [
  {
    title: "Period and filters",
    items: [
      [
        "Period",
        'Days in the workspace\'s time zone. "Last 30 days" counts today as day one; a custom range runs from midnight to midnight; All reaches back three years. Changes compare with the same length just before.',
      ],
      ["Rep filter", "On deal numbers it means the deal's AE; on activity numbers, whoever did the work. Pods are the US and Rest-of-World rosters the pod reports use."],
      [
        "Geography",
        "America (US, Canada, Latin America and the like), Rest of the World (everything else), or No geography. Activity counts in its deal's or contact's region, whoever owns them.",
      ],
      ["Small samples", "Below ten, a change shows as a count (+2) rather than a percentage, and rates are greyed: three deals can't carry a trend."],
    ],
  },
  {
    title: "Overview",
    items: [
      ["New pipeline", "The amount of every deal created in the period."],
      ["Stage milestones", "Companies reaching a stage for the first time in the period; each company counts once. Closed won counts deals and their amounts."],
      [
        "Win rate",
        "Won ÷ (won + lost) among deals that ended in the period. Lost is Closed Lost, or Not a Fit, Cold or Nurture after the deal reached Qualified; earlier, it's a disqualification and stays out. On Hold, Backlog and Churned are parked and stay out too.",
      ],
      ["Sales cycle", "Days from a deal's creation to its win, for the period's wins: the median, with the slowest quarter (75th percentile) beside it."],
      ["What changed", "New deals, deals that moved forward, wins, losses, dates of meeting pushed later, and amounts raised or cut in the period, read from each deal's history."],
      ["Meetings booked", "Demos first scheduled in the period, by when the meeting is (as of today) and who it's with. Direct SQL means booked with a VP, SVP or Head/Chief."],
    ],
  },
  {
    title: "Pipeline and forecast",
    items: [
      ["Open pipeline", "Live deals in an open stage right now. Weighted multiplies each amount by its stage's probability (Settings → Pipeline)."],
      [
        "Deals at risk",
        "Stuck: longer in the stage than its business-day limit (Settings → Pipeline), as on the Deals board. Date passed or No date: the date of meeting. No touch: nothing from our side in 14 days. Date pushed: the date of meeting moved later twice or more.",
      ],
      ["Red alerts", "Fixed calendar-day limits per stage, the ones the classic pipeline view used."],
      [
        "Forecast",
        "Won so far, then open deals whose real close date (set by the AE) falls in the period. Commit, Best case and Pipeline are the deal's MEDDPICC forecast category, as its page shows; AE committed is the rep's own call.",
      ],
    ],
  },
  {
    title: "Funnel",
    items: [
      [
        "Conversion by month created",
        "Deals grouped by the month they were created and followed to every stage they've reached; a skipped stage counts as passed. This is the real conversion rate. Young months haven't had time to finish.",
      ],
      ["Stage moves in the period", "Each step's moves in the period against the deals in its first stage when the period began. It measures flow, so it can pass 100%."],
      ["Left the pipeline", "Deals that moved from a pipeline stage into an exit stage in the period."],
    ],
  },
  {
    title: "Team and incentives",
    items: [
      ["Touches", "Calls + emails sent + LinkedIn touches. Meetings are counted separately."],
      ["Calls", "One per call, early-stage deals only. Connected uses the call's outcome, or a talk time of a minute or more."],
      ["Emails", "Each message once, manual or Instantly; credited to the mailbox that sent it. Replies are per email received."],
      [
        "Who gets credit",
        "Calls and LinkedIn: whoever logged them. Email opens: the deal's or contact's owner. Demos: the deal's SDR (or the account's), and its AE on the AE board.",
      ],
      ["Meetings", "Meetings with prospects from the calendar, tl;dv or logged by hand, duplicates merged. Cancelled ones are left out; no-shows still count."],
      [
        "SDR incentive",
        "An SQL is a Direct SQL (a demo done with a VP, SVP or Head/Chief) or a Qualified SQL (qualified with a Director, Senior Director or AVP), each deal once, against the SDR's target for the calendar week, month or quarter.",
      ],
    ],
  },
];

/** Every number's definition in one place, so nobody has to guess what a tile counts. */
export function HowWeCount() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>
        <BookOpen /> How we count
      </Button>
      {open ? (
        <Dialog
          open
          side="right"
          className="w-[min(36rem,100vw)]"
          onOpenChange={(next) => !next && setOpen(false)}
          title="How we count"
          description="Overview milestones and the Team numbers use the same definitions as the daily pod report and the weekly report."
        >
          <div className="flex flex-col gap-5">
            {SECTIONS.map((section) => (
              <section key={section.title}>
                <h3 className="text-xs font-medium tracking-wide text-fg-muted uppercase">{section.title}</h3>
                <dl className="mt-2 flex flex-col gap-2.5 text-sm">
                  {section.items.map(([term, definition]) => (
                    <div key={term}>
                      <dt className="font-medium text-fg">{term}</dt>
                      <dd className="text-fg-muted">{definition}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            ))}
          </div>
        </Dialog>
      ) : null}
    </>
  );
}
