"""Studio slot dispatch for the event agents (kept here so sourcing/runs.py stays small).

runs.py asks `BUILD` for a slot's payload builder and `FINISH` for its result handler.
"""

from gtm.modules.events import accounts_slots, checklist_run, during_agents, fit_research, logistics_goodies, results_review

BUILD = {
    checklist_run.SLOT: checklist_run.build,
    logistics_goodies.SLOT: logistics_goodies.build_payload,
    **dict.fromkeys(during_agents.SLOTS, during_agents.build),
    results_review.SLOT: results_review.build,
    fit_research.SLOT: fit_research.build,
    **accounts_slots.BUILD,
}
FINISH = {
    checklist_run.SLOT: checklist_run.finish,
    logistics_goodies.SLOT: logistics_goodies.finish,
    **dict.fromkeys(during_agents.SLOTS, during_agents.finish),
    results_review.SLOT: results_review.finish,
    fit_research.SLOT: fit_research.finish,
    **accounts_slots.FINISH,
}
