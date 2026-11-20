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
      [
        "Rep filter",
        "On deal numbers it means the deal's AE or SDR; on activity numbers, whoever did the work. Pods are the US and India rosters the pod reports use.",
      ],
      [
        "Geography",
        "America, Rest of the World or No geography. Activity counts in its deal's or contact's region, whoever owns them.",
      ],
      [
        "Small samples",
        "Below ten, a change shows as a count (+2) rather than a percentage, and rates are greyed: three deals can't carry a trend.",
      ],
      [
        "Left out everywhere",
        "Test deals, test sourcing rows and test contacts. Instantly history imported by the migration stays on the timeline and under Older campaigns, and counts in nobody's activity.",
      ],
      [
        "Solid, Partial, Since 1 Nov",
        "How far a number can be leaned on. Solid: recorded as it happens. Partial: some of it isn't recorded, and the hover says what. Since 1 Nov: new work, with no history before that.",
      ],
    ],
  },
  {
    title: "Funnel",
    items: [
      [
        "Each row",
        "Accounts, once each, that passed the step in the period. They're different accounts from row to row, so it shows flow. Conversion under Deals follows one group over time.",
      ],
      [
        "Reached",
        "Someone on the team called, emailed or sent a LinkedIn touch to anyone at the account. Accounts where a deal is being worked, and customers, are not outreach: their calls, emails and LinkedIn touches are left out everywhere (Activity, My numbers, Quota).",
      ],
      [
        "Responded",
        "A call there connected, someone there emailed back or someone wrote back on LinkedIn.",
      ],
      ["Meeting booked to Won", "The first time the account's deal reached that stage, each account once. A person's numbers count deals instead: each deal they own or sourced that moved into the stage in the period, once."],
    ],
  },
  {
    title: "Sourcing, accounts and prospecting",
    items: [
      [
        "Researched",
        "Rows from the Sourcing agent. There's no history before 1 Nov; older accounts came from file uploads.",
      ],
      ["Parked", "Account status Not a fit, Cold or Do not contact."],
      [
        "Quiet 30 days",
        "Not parked, and nobody at the account was touched in 30 days.",
      ],
      [
        "Waiting for review",
        "People from the Prospecting agent that nobody has accepted yet.",
      ],
      [
        "Verified",
        "The address was checked and is good. Everything else reads unknown, whatever its old grade.",
      ],
    ],
  },
  {
    title: "Activity and campaigns",
    items: [
      [
        "People reached",
        "Different people called, emailed or touched on LinkedIn by this person in the period.",
      ],
      [
        "Calls",
        "One per call, early-stage deals only. Connected is the outcome the rep logged; talk time isn't recorded.",
      ],
      [
        "Emails",
        "Each message once, manual or Instantly; credited to the mailbox that sent it.",
      ],
      [
        "Responded",
        "Different people whose call connected or who emailed back. Positive and negative are their latest outcome.",
      ],
      [
        "New meetings",
        "For an AE: deals they own where the account reached Demo scheduled for the first time in the period, each once, the same rule as Meeting booked on the Funnel. A repeat meeting, a deal coming back to Demo scheduled, or a second deal at the account isn't new. Meetings counts every meeting with prospects, repeats included, on the day of the meeting. New meetings counts the day the deal got there, so a meeting booked for next week counts now and it can read higher than Meetings.",
      ],
      [
        "Who gets credit",
        "Calls and LinkedIn: whoever logged them. Meetings booked: the deal's SDR. New meetings: the deal's AE. Demos: the deal's SDR on the SDR table, its AE on the AE table, and either under Also selling.",
      ],
      [
        "Campaigns",
        "Sent, replied, positive, meetings, LinkedIn accepted, calls connected and bounced. There is no open or click tracking.",
      ],
    ],
  },
  {
    title: "Deals",
    items: [
      [
        "Qualified pipeline",
        "Open deals in Qualified or later, the same as the sales plan.",
      ],
      [
        "In demo stage, Early",
        "Demo scheduled and Demo done; Reprospect and Marketing lead. Early isn't counted as pipeline.",
      ],
      [
        "Momentum",
        "The deal assistant's read of each open deal: on track, slowing or stalled.",
      ],
      [
        "Win rate",
        "Won ÷ (won + lost) among deals that ended in the period. Lost is Closed Lost, or Not a Fit, Cold or Nurture after the deal reached Qualified; earlier, it's a disqualification and stays out. On Hold, Backlog and Churned are parked and stay out too.",
      ],
      [
        "Deals at risk",
        "Stuck: longer in the stage than its business-day limit (Settings → Pipeline). Date passed or No date: the date of meeting. No touch: nothing from our side in 14 days. Date pushed: the date of meeting moved later twice or more.",
      ],
      [
        "Forecast",
        "Won so far, then open deals whose real close date (set by the AE) falls in the period, by the deal's MEDDPICC forecast category.",
      ],
      [
        "Attainment",
        "First-year ACV won in the quarter against quota; open qualified pipeline against three times quota.",
      ],
      [
        "Conversion",
        "Deals grouped by the month they were created and followed to every stage they've reached. Deals carrying the 20 Feb import date are left out.",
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
          description="Activity and milestones use the same definitions as the daily pod report and the weekly report."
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
