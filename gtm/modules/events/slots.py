"""Studio slot dispatch for the event agents (kept here so sourcing/runs.py stays small).

runs.py asks `BUILD` for a slot's payload builder and `FINISH` for its result handler.
"""

from gtm.modules.events import accounts_fit, checklist_run, during_agents, logistics_goodies

BUILD = {
    checklist_run.SLOT: checklist_run.build,
    accounts_fit.FIT_SLOT: accounts_fit.build_fit,
    accounts_fit.RANK_SLOT: accounts_fit.build_rank,
    logistics_goodies.SLOT: logistics_goodies.build_payload,
    **dict.fromkeys(during_agents.SLOTS, during_agents.build),
}
FINISH = {
    checklist_run.SLOT: checklist_run.finish,
    accounts_fit.FIT_SLOT: accounts_fit.finish_fit,
    accounts_fit.RANK_SLOT: accounts_fit.finish_rank,
    logistics_goodies.SLOT: logistics_goodies.finish,
    **dict.fromkeys(during_agents.SLOTS, during_agents.finish),
}
