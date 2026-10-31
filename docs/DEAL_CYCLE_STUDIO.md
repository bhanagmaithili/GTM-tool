# Deal cycle: what the CRM and Studio expect of each other

For whoever builds the `deal_cycle` workflow and the `deal_cycle.single` agent in Agent Studio. Spec section 33.11, 33.14 to 33.16. None of this has run against the real Studio yet: it has only run against a fake.

## The two slots

| Slot | Kind | Used for |
|---|---|---|
| `deal_cycle` | Workflow, started through its webhook | Meeting booked, meeting ended, inbound email, daily watch at 06:00 PT, Refresh deal, the day before a meeting, closed lost |
| `deal_cycle.single` | Agent, through `runAgent` | One draft or one document: Regenerate, a reminder they asked for, a reschedule answer |

Both end with `post_studio_result`, carrying `crm_run_id`.

## The payload

As in spec 33.11 and 33.14 to 33.16: `event`, `crm_run_id`, `deal` (with `owner`, `sdr`, `motion`, `package`, `industry`), `account`, `contacts`, `meetings` (with `notes`, `transcript`, `notes_url`, `attachments`), `emails`, `activities`, `commitments`, `stage_notes`, `previous_assessment`, `prompts`, `sales_library`, `beacon_facts`, `fx`, `proof_points`, `beacon_team`.

The CRM also sends `previous_note`, `pauses` and `meeting_id`. A `deal_cycle.single` run also has `mode: "single"`, `prompt_key`, and any of `instruction`, `slots`, `to` and `cc`.

## The output

Everything in spec 33.11 and 33.16 is read: `assessment`, `suggested_updates`, `deal_note`, `momentum`, `commitments`, `drafts`, `documents`, `documents.documents[]`, `documents.roi_model`, `prep` and `alerts`.

**These aren't in the spec, and the CRM needs them. Studio has to confirm each one:**

| Field | What it's for |
|---|---|
| `brief` (markdown), `highlights` (text) | The account brief and the short card (33.2). The spec names the prompts but no output field |
| `reply: {kind, answers, proposed_slots, new_attendees, return_date, from, positive, meeting_booked}` | Reply handling (33.2). `kind` is `answered`, `reschedule`, `cancelled`, `colleagues` or `out_of_office`. Slice 4's reply agent isn't built, so this comes from the deal_cycle run on `inbound_email` |
| `next_meeting: {agreed, invite_exists, title, minutes, attendees, after}` | A draft invite when a next meeting was agreed and there's no invite (33.3) |
| `loss_review` (text) | The closed-lost review (33.10) |
| `contains_pricing` on a draft or document | Optional. The CRM also looks for pricing itself |
| `momentum: {status, reason}` or a plain status | A reason is what lets the agent overrule the watch rules for the day |
| `deal_note` keys `stands`, `blocking`, `warm`, `engage`, `next_action` | What the pages show. A plain string goes in `stands` |
| `assessment.learned`, `assessment.meddpicc.{element}.{score, evidence, gap}`, `assessment.competitors` | What the pages show, and the competitor watch rule |
| A single run's output: `{subject, body, attachments, ae_checklist}` or `{title, content_markdown}` | One draft or one document |

## What the CRM does to what comes back

- Every attachment URL has to match the library exactly. A near miss is swapped for the row of the same name, and anything else is removed and flagged on the card. Internal rows are never attached.
- Anything mentioning pricing, discounts or commercial terms waits for John or Rakesh.
- A recipient who's asked not to be contacted is taken off.
- Nothing's sent until a rep clicks Approve.
