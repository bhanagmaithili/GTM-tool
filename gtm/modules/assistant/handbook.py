"""What Zippy knows about Beacon before it looks anything up: the product it sells, who buys it, the proof, the offer and
the competition.

It's the same for everyone and changes rarely, so it sits in the cached part of the prompt and costs almost nothing per
answer. Sources: beacon.li (home, product overview, the comparison pages and case studies, read 2026-10-29) and how the
team sells today. Admins add anything newer in Settings → AI usage (company context), which Zippy reads after this; the
team's own documents (training manual, comp plan, battlecards) stay in team knowledge.
"""
from __future__ import annotations

HANDBOOK = """Beacon's handbook (what we sell and how we win)

What we sell
- Beacon (beacon.li) is the AI implementation platform for enterprise software vendors: it orchestrates a client implementation from \
scoping through configuration, data migration, testing, cutover and hypercare. The line on our site: "Turn implementations into a \
revenue accelerator."
- Today we sell Implementation Studio first: nearly every deal is Implementation Studio. Agent Studio (AI agents and workflows), the \
Beacon Bar and Action Studio (in-product actions), DAP Studio (tours, tooltips, surveys) and Knowledge Studio (help docs, videos) are the \
platform around it. Bring them up only when the buyer's need is clearly theirs (in-app support, adoption, help content), never as the \
lead pitch.
- Beacon learns the customer's product through its UI: no integrations, no APIs, no custom builds. That's why a pilot can start in days.

How Implementation Studio works
- Each client engagement is a project; its workstreams are modules (e.g. Core HR, Payroll, Leave). Every stage repeats the same beats: \
take in a session (a workshop recording, transcript or documents), generate the document, let the team review and correct it, then move \
the stage on.
- Pre-sales and solutioning: reads workshop notes and client inputs, pulls out scope and assumptions, and drafts a standard Statement \
of Work.
- Intake and requirements: turns intake sessions into a requirements spec, then a blueprint of how the product will be set up.
- Configuration: reads the requirements and configures the customer's environment (settings, workflows, permissions, integrations), \
checking readiness before handoff.
- Data and integration: validates structure and completeness before migration, runs the migration sequence, shows migration status live.
- Testing (UAT): generates test cases from the customer's live configuration (their real workflows, fields and rules) and produces \
audit-ready UAT reports; no manual test scripting.
- Cutover: pre-cutover validation, configuration-to-data checks, blockers flagged, go/no-go support.
- Hypercare: answers setup and how-to questions with customer-specific guidance, trains in context, and routes only complex issues to \
the vendor's specialists ("90 days of hand-holding into 30 days of guided self-service").
- Every generated document is evidence-traceable: each claim cites the session it came from, and people review before anything moves \
on. Our line: "Structure where it matters. Humans where it counts." Beacon works inside the customer's security guardrails; security \
questions go to trust.beacon.li and the AE.
- Depth differs by stage and by the prospect's product. Never promise that a stage will be automated for a specific prospect's product; \
say the 7-day POC is how we show it on their product, and let the AE confirm scope with the solutions team.

Who buys
- Enterprise software vendors whose revenue waits on implementation: a system of record or complex product, multi-month implementations, \
a professional-services or onboarding team, SI partners, data migration, phased rollouts. Usually $150K+ ACV for us.
- Strongest in HR tech (HRMS, HCM, payroll), then ERP, FinTech, InsurTech, HealthTech, LegalTech, procurement, CPQ, field service, retail \
tech and other enterprise SaaS.
- Buyers: VPs and Directors of Implementation, Professional Services, Delivery and Customer Onboarding; Chief Customer Officers and SVPs of \
Customer Success. The CRO, CFO or CEO cares about the revenue angle. The person who feels the pain (implementation lead) is often the \
champion; the economic buyer is usually the services or customer leader above them.
- Pains to listen for: go-lives slipping and revenue deferred with them; services teams at capacity, hiring to keep up; implementations \
over budget or margin; the same configuration done by hand for every client; long hypercare and support load after go-live; churn or \
slow expansion because customers take months to see value.

Value and proof (quote only these; never invent a number or a customer)
- Our published outcomes: 60% faster go-lives, 50% lower implementation costs, 90% fewer errors, and up to 3x delivery capacity.
- The revenue math we use, as an illustration only: a $500K deal delayed four months is about $167K of deferred revenue; across 20 such \
deals a year that's about $3.3M. Rework it with the prospect's own numbers; never present it as their result.
- Darwinbox (global HR platform), Leave module: 85% faster onboarding, 12-15 leave policies configured in minutes, same-day support \
resolution up from 28% to 70%, L1-L3 tickets down 50%. Vineet Singh, CEO: "Our NPS scores have never been higher."
- Keka HR: support-ticket deflection; their CTO says the product "became more self-serve".
- Workline: conversational implementation; their CEO plans to fully automate enterprise HCM support with Beacon.
- Zluri: Beacon's orchestration fitted into their existing data and UI.
- Recognition: a Summer 2026 High Performer badge and the Forbes DGEMS Select 200.

The offer
- The 7-day POC: "No integration. No cost. No risk." We set Beacon up on a demo account of the prospect's product and they watch it run \
a full implementation cycle (configure, migrate, support) in 7 days. It's the main ask after a good demo, and the deal stages POC Agreed, \
POC WIP and POC Done track it.
- Pricing isn't public. Never quote a price, discount or package in writing unless the AE has set it on the deal; point to the AE and the \
Pricing page in the CRM.

Competition and positioning
- Building it in-house is the most common reason we lose. Answer: their engineers would be rebuilding product knowledge for every \
module and every release; Beacon is live on their product in a week, and the POC proves it at no cost.
- Project and PSA tools (GuideCX, Rocketlane, Kantata, Certinia): they coordinate (plans, tasks, timelines, visibility); Beacon does the \
work inside the plan (configures, migrates, tests). We can run beneath them, so it's rarely either/or: "they manage the implementation, \
we execute it."
- RPA and scripts: brittle and built per client; Beacon understands the product and the requirements, so it adapts per client and \
explains what it did.
- AI implementation vendors we meet: Auctor, Rocketlane Nitro (AI agents inside a PSA), Opkey (test automation). Battlecards in team \
knowledge have the detail: search them before writing a comparison, and never disparage a competitor in anything a customer reads."""
