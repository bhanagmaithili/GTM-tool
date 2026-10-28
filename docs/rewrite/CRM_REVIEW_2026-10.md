# The CRM, reviewed (October 2026)

What this covers: whether each part of the CRM is in the right place, works, helps the team, and is needed at all.

How it was checked:
- **An inventory of every page**, and of the API, jobs and alerts behind it: what each reads, writes and sends.
- **How seven CRMs organise the same work** for a team of about a dozen sellers: HubSpot, Pipedrive, Close, Attio, Salesforce, folk and Twenty.
- **Beacon's own process**: SDR and AE pods, the FY27 plan, inbound approval and routing.

## In short

- **The overall shape is right**, and it matches what works elsewhere at this size:
  - one daily queue (My day);
  - the records (Accounts, Prospects) plus Pipeline and Meetings at the top;
  - outreach grouped under Engage, and the numbers under Insights;
  - settings split by who they're for.
- **Most problems were underneath**, not in the layout:
  - things saved that no screen showed;
  - settings that nothing read;
  - alerts that never fired;
  - plan credit that could be missed;
  - leftovers from tools the team dropped (Aircall, ClickUp, the classic app).
- **Sequences were the weakest area.** Three overlapping "sequence" systems are now one engine and one builder.

## What changed

### Sequences, rebuilt (df7dda0e)

- **The builder:**
  - Steps sit in one column, with a "+" between them. There are seven kinds of step: an automatic email, an email to check first, a call, LinkedIn, WhatsApp, another task, or an Instantly campaign.
  - Each card says when it happens and anything special about it.
  - A preview shows the sequence for a real prospect, in their time zone.
  - It's versioned: changing a live sequence makes a draft, and people already in it keep their version.
- **Sending:** emails go from each rep's own Gmail, in the prospect's hours, under a daily cap, and reply in the same thread. Nothing sends with a blank field.
- **Stopping:** one set of rules stops it, checked before every send and every task. It stops on a reply, a bounce, an opt-out, a meeting or a deal, and pauses during an out-of-office.
- **Daily work:** each step lands on My day with its one action. **Work through steps** goes through them one after another.
- **Removed:**
  - the account "Launch campaign", which sent the first prospect's personalised emails to everyone at the account;
  - the per-prospect AI sequence and its one-off Instantly campaigns;
  - the classic cadence scheduler and the "sequence plan" written into every prospect.

### Where things live

- **Settings are grouped by job:**
  - Your account
  - Sales process: Pipeline, Fields, Sales plan, Alerts, Lead routing, Sequences
  - Team & access: Team, Roles & permissions, Access log
  - AI & knowledge: Team knowledge, Meeting prep, AI usage
  - Data & delivery: General, Reports, Integrations
  - Admin tools
  
  The old "Workspace" group had 13 unrelated items.
- **The phone setting joined Email & calendar.** The "ring my phone when I click Call" toggle had a page to itself; it's now on **Email, calendar & phone**, and the old link still lands there.
- **Data room moved to Engage**, next to Sequences. It holds what reps share with buyers, so it isn't analytics.

### Things that weren't working

- **Lead approvers couldn't approve.** The approvers named in Lead routing could approve on the server, but the page only checked the "Approve inbound leads" permission. The server now decides who can act.
- **Nobody heard about leads waiting for approval.** There's a new alert rule, "A lead is waiting for approval". Like every rule it starts off, so switch it on in Settings → Alerts. It tells the approvers named in Lead routing, or, with none named, whoever has the approve permission.
- **The pickup alert reused another alert's type.** It now sends its own, "Lead not picked up in time".
- **Two settings decided the deal review threshold.** The Sales plan had "Deal review after" and the alert had its own number. The alert now uses the plan's number, and its own field is gone.
- **17 of the 29 inbox alert types were never sent.** They're now marked retired (they still label old items), and one that should have been sent now is.
- **"Preview as role" did nothing.** It only changed a label. It's removed; "View as a teammate" stays.
- **The note on a follow-up was never shown.** A follow-up set with a note reminded the rep without it. The reminder now says the note.
- **Queued research credited nobody.** The plan counts "accounts researched and scored", but research run in the background didn't record who asked for it. That covered "Research with AI", the bulk research button, and the research that runs after adding or importing accounts. Now every research or enrichment run credits whoever asked, whether queued or immediate, and a finished run counts even when the score didn't change.
- **Closed Won didn't ask for the first-year ACV**, which the AE plan is measured on. AEs also couldn't add it later, because a won deal is locked. There's a new stage rule, "First-year ACV: required". When it's on, moving a deal to Closed Won asks for the ACV, prefilled from the deal value; Zippy follows the same rule.
  - **To do:** your saved stage rules predate this rule, so switch it on once in Settings → Pipeline → Closed Won → rules.
- **AEs couldn't see the first meetings they must mark**, and SDR points wait on that call. My day now has **First meetings to mark**, with the deadline and a "Mark it" button. The "first meeting isn't marked" alert now skips meetings from before the plan began, as My day does.
- **The Meetings "Fireflies" filter always showed nothing.** Fireflies logs transcripts, not meetings, so the filter is gone.

### Leftovers removed

- **Aircall** wording in the call history and the reports settings. The old webhook stays until its traffic is checked.
- **The ClickUp import script.** The filters that keep old ClickUp-imported rows out of lists stay, because prod rows still carry them.
- **Links in alerts, search, tasks and Zippy** pointed at classic paths (`/pipeline?deal=`, `/account-sourcing/`); they now go straight to the deal, account or prospect page.
- **Search's "Knowledge" section** opened a page that no longer exists, and nothing fills it.
- **Dead code:**
  - nine API client functions nothing called;
  - the classic Outreach AI settings endpoints;
  - the classic sequence endpoints (about 33 classic routes in all).
- **Copy that still talked about "the classic app"** in Fields & options and Lead routing.

## Page by page: does it help, is it needed?

| Area | Verdict | Why |
|---|---|---|
| My day | Keep: the one place to work | Every item to act on lands here with one button: callbacks, sequence steps, replies, new leads, deals to move, meetings to log. The best tools for teams this size work from a single queue. |
| Pipeline | Keep | The board, the table and the deal panel are used daily. Next step: a review mode (see below). |
| Meetings | Keep as a top-level page | First meetings decide SDR points, and prep and outcome logging are core work. |
| Accounts, Prospects | Keep | These are the records everything else hangs off. |
| Sequences | Rebuilt | See above. |
| Data room | Keep, moved to Engage | It's collateral reps share with buyers. Next step: show the right items on the deal by stage. |
| Marketing inbound | Keep | It's where marketing and the approvers work: triage, approval, routing, the funnel. Reps pick up leads on My day, which already shows how late each pickup is. |
| Analytics | Keep for trends and the funnel | Its Team tab overlaps the Sales plan's Team view (see below). |
| Sales plan | Keep | Every target and the comp plan's rules live here. |
| Inbox | Overlaps My day | It has a separate "Needs action" box next to My day's. Next step below. |
| Tasks | Keep as My day's full list | "All tasks" is the same items without the date limit. |
| Zippy | Keep | It proposes and people apply; it never writes on its own. |
| Account Opportunity / MEDDPICC panel | Question for you | Filled on 0 of 1,602 accounts, and deals already carry MEDDPICC. |

## What I'd do next (not done)

1. **Move the Inbox's "Needs action" into My day, and turn the Inbox into the bell's drawer** for updates and history. Two queues of things to do drift apart; Close, Pipedrive and Salesforce each folded theirs into one.
2. **Make one manager table out of Analytics › Team and Sales plan › Team**: attainment or points, pace against the activity targets, pipeline coverage, and the activity mix, with links to the deals and meetings behind each number.
3. **Turn the forecast into a review mode of Pipeline**, with "changed since the last review" for amount, close date, stage and owner. That's how the weekly pipeline review runs in Salesforce and HubSpot.
4. **Show credit on the record.** The meeting shows the points it earned, or why not. A won deal shows the first-year ACV credited. Add "how we count" and a Flag to dispute it.
5. **Log page use per role and week**, so later cuts rest on data rather than guesses.
6. **Show a follow-up's note on My day.** The reminder now carries the note, but My day's follow-up row still shows only the last call's notes.

## Your answers, and what followed

1. **The account Opportunity / MEDDPICC panel: removed.** No account had any of it filled in, and each deal keeps its own MEDDPICC. The columns and any old values stay in the database, and History still names old changes to them.
2. **The closed-won ClickUp task: kept.** It only appears when a won deal's own emails or notes say the client's ClickUp account still needs creating. That's the delivery team's workspace, not the dropped CRM import, and it has never fired on its own.
3. **The fallback reminder list for unpicked leads: left as it is** for now. It's only used while Lead routing's pickup rule is off.
4. **Alerts for replies, opens and clicks: replies only.** The new rule "A prospect replied" is on from the start and can be switched off in Settings → Alerts, along with who else hears.
   - It tells the prospect's SDR (their AE when there's no SDR) within minutes.
   - It skips a reply that came into their own Gmail, where they already have it.
   - Instantly replies land outside Gmail, so those always reach them.
   - Opens and clicks never alert. Apple Mail opens every email and link scanners click every link, so both fire without a person, and sequences send plain text without tracking anyway.
5. **Old inbox items of retired types: moved to Done.** Migration 174 marks any still-open ones done and read, without deleting them, so they stop sitting in Needs action. Its downgrade reopens them.
