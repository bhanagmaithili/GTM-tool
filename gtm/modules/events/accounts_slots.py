"""The Studio jobs of an event's accounts and passes, by slot: what builds each one's input and what takes its answer in (wired once in sourcing/runs.py)."""
from __future__ import annotations

from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import passes_suggest as suggest

BUILD = {fit.FIT_SLOT: fit.build_fit, fit.RANK_SLOT: fit.build_rank, suggest.SLOT: suggest.build}
FINISH = {fit.FIT_SLOT: fit.finish_fit, fit.RANK_SLOT: fit.finish_rank, suggest.SLOT: suggest.finish}
