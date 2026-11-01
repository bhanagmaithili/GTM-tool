# Deal cycle: what the CRM and Studio expect of each other

Spec sections 33.11, 33.14 to 33.16. Studio's team confirmed the contract on 2026-10-31. The CRM is built to these shapes, and has only run against a fake so far.

## The two slots

| Slot | Kind | Studio ID | Used for |
|---|---|---|---|
| `deal_cycle` | Workflow, started through its webhook | `6ae5a3ec8efcc0459a710fdf` | Meeting booked, meeting ended, a reply, the deal watch, Refresh deal, the day before a meeting, closed lost |
| `deal_cycle.single` | Agent (Deal Assistant), through `runAgent` | `6ae5a3cc5326a7cb6afb93a1` | One draft or one document: Regenerate, a reminder they asked for, a reschedule answer |

The IDs are seeded. The webhook is pasted in Settings → Agents & Workflows, and holds its own key, so it never goes in a file. It's the address from Studio's Triggers page, which starts `https://edge.beacon.li/api/v1/external/webhook/`. Both slots end with `post_studio_result`, carrying `crm_run_id`.

## The events

| `event` | When |
|---|---|
| `meeting_booked` | A calendar invite is detected, or a deal is moved to Demo scheduled with no invite |
| `brief_refresh` | The evening before a meeting, or colleagues were added |
| `meeting_ended` | Notes were found or pasted |
| `reply_received` | An email from outside on a live deal |
| `deal_watch` | Daily from 06:00 PT, and only when something's due (below) |
| `closed_lost` | A deal moved to Closed lost |
| `day_before` | Their questions are unanswered, on the morning of the prospect's day before |
| `refresh` | Refresh deal on the deal page |

A `meeting_booked` run that ends `no_result` or `failed` with no brief written since is sent again, once every 6 hours and at most 3 times per meeting. A repeating invite retries only its earliest meeting. A closed deal, or a deal whose company already has a won deal, isn't sent again.

`day_before` and `refresh` weren't in Studio's confirmation. The CRM reads the usual fields from them. **Studio to confirm.**

### When the deal watch runs

Every open deal gets the watch rules each day, which cost nothing. A run starts only when one of these is true, and the payload's `watch_reasons` says which:

- no activity for 5 or more days
- a meeting in the next 48 hours, or one that ended in the last 24
- a commitment due in the next 24 hours, or overdue
- the stage stuck past its limit (Settings → Pipeline, or 10 business days for legal and commercial)

A deal where nothing has changed since its last finished run is skipped. A failed run is tried again the next day.

## The payload

`event`, `crm_run_id`, `deal` (with `owner`, `sdr`, `motion`, `package`, `industry`, `close_date`, `date_of_meeting`), `account`, `contacts`, `meetings` (with `start`, `end`, `time_zone`, `notes`, `transcript`, `notes_url`, `attachments`), `emails`, `activities`, `commitments`, `stage_notes`, `previous_assessment`, `prompts`, `sales_library`, `beacon_facts`, `fx`, `proof_points`, `beacon_team`, `prospect_timezone`.

`deal.close_date` is the real close date, set by hand or by accepting a suggested `close_date`, and it's empty on many deals. `deal.date_of_meeting` is the field every screen calls Date of meeting.

The CRM also sends `previous_note`, `pauses`, `meeting_id` and, on a watch run, `watch_reasons`. A `deal_cycle.single` run also has `mode: "single"`, `prompt_key`, and any of `instruction`, `slots`, `to` and `cc`.

## The output, by event

| Event | Output |
|---|---|
| `meeting_booked`, `brief_refresh` | `{brief: {brief_markdown, highlights_text, attendees[]}, intro: {drafts[]}}` |
| `meeting_ended` | `{assessment, pack, documents: {documents[], roi_model}, prep}` |
| `deal_watch` | `{prep}` |
| `reply_received` | `{reply: {classification, answers[], proposed_slots[], return_date, new_attendees[], drafts[]}}` |
| `closed_lost` | `{loss_review: {reason_category, reason, evidence[], lessons[], reengage_date, nurture}}` |

- **`assessment.suggested_updates`** has one key per field. `next_meeting: {agreed, when, who}` is the next meeting, and the rest are what the AE can accept with a click (`close_date`, `amount`, `next_step`, and so on), each a plain value or `{value, reason}`.
- **`pack.invite`** is the draft invite. The CRM reads `title`, `minutes` or `duration_minutes`, `attendees`, and `start` or `when`, and only drafts one if a next meeting was agreed and the calendar has none. It uses the agreed time if everyone at Beacon is free, otherwise the first time that works.
- **`reply.classification`** is `answered_questions`, `reschedule`, `decline`, `added_colleagues`, `out_of_office` or `other`. `proposed_slots` are ISO times, and one with no offset is read on the prospect's clock.
- **`roi_model`** is `{template_link, currency: "USD", inputs: [{label, value, unit, source}], assumptions, gaps}`. The CRM copies the template and fills it in. Tested by Studio's team: it reproduces the Zellis model the team sent ($2.02M a year).
- **`deal.before_after`** comes as two entries in `documents[]` with that `prompt_key`, which the CRM joins into one doc, ordered by `part` if they have one. It carries a `flow` object and the CRM draws the charts from it.

Spec 33.11's own fields (`drafts`, `deal_note`, `momentum`, `commitments`, `alerts`) are read from the top level, `assessment` or `pack`, wherever they come. Fields the CRM doesn't recognise are written to the log by name, never by value.

### Still to confirm with Studio

| What | Why it matters | What the CRM does meanwhile |
|---|---|---|
| Where `pack` keeps its drafts | The confirmation names `pack.invite` only | Reads `pack.drafts[]`. If they're elsewhere, the follow-up email won't appear, and the log names the field |
| The shape of `flow` | The confirmation says it exists | Reads `today` or `before`, and `with_beacon` or `after`, as Mermaid, a list of steps, or `{steps}` or `{nodes, edges}`. One list of steps draws both charts. Each step's text is `label`, `step`, `name`, `title` or `text`, and its `type` picks the colour. If it can't be read, the doc is made anyway and the card says so |
| The deal note on `deal_watch` | That event returns `{prep}` only, and 33.13 wants a current note on every deal | The note refreshes after meetings and replies. On a watch run only `prep` changes, plus the CRM's own momentum and flags |
| A single run's output | Not in the confirmation | Reads `{subject, body, attachments, ae_checklist}` or `{title, content_markdown}` |

## What the CRM does to what comes back

- Every attachment URL has to match the library exactly. The agent sometimes changes a character, so a near miss is swapped for the row of the same name, and anything else is removed and flagged on the card.
- Internal rows, rows that aren't Live or Current, and links that failed the check are never attached. Broken links are on Settings → Sales Library and in Annie's morning digest.
- A draft or document saying ISO 42001 is flagged, and that claim can't be added to Beacon facts.
- Anything mentioning pricing, discounts or commercial terms waits for John, then Rakesh, whose approval is final.
- `deal.reschedule_confirm`, `deal.reschedule_options` and `deal.cancelled` from a `reply_received` run are dropped. The CRM checks Beacon's calendars first, then asks `deal_cycle.single` for them, so no draft promises a time nobody has checked.
- A recipient who's asked not to be contacted is taken off.
- Nothing's sent until a rep clicks Approve.
