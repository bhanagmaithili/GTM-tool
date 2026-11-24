"""``run-all``: the three phases of Rakesh's run order (24 Nov 2026), with a gate between them.

PHASE 1  track A (A1, A2, A3, A4) and track P (P1, P2, P3, P4, then T), side by side.
PHASE 2  track F (find people for accounts with 3 or fewer prospects, each found person enriched in the same pass), only after phase 1.
PHASE 3  the last tiers: A5 (parked-stage and not-a-fit / do-not-contact accounts) and P6 (their prospects), side by side, after F.
The shared ceiling is the account's live balance minus a 5% reserve, read again before every phase. All tracks share ONE client (per-endpoint token buckets, one global cap) and ONE credit ledger (the ceiling), and each keeps its own journal in --journal-dir (rerun with the same directory to resume).
A phase starts only when every track of the one before has ended: finished, held by the ceiling, or stopped on a failure threshold. A failure stop is never passed over silently: it is journalled and printed, and the run
STOPS THERE unless ``go_on_after_stop`` is set (the operator's explicit word that the later phases may start anyway). A refusal for credits (402) halts every track and every later phase.
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable

from gtm.tools import crustdata_journal as journal
from gtm.tools.crustdata_limits import Ledger

PHASES: dict[int, dict[str, list[str]]] = {
    1: {"A": ["A1", "A2", "A3", "A4"], "P": ["P1", "P2", "P3", "P4", "T"]},
    2: {"F": ["A1", "A2", "A3", "A4", "A5"]},
    3: {"A": ["A5"], "P": ["P6"]},
}
Runner = Callable[[int, str, list[str], str], Awaitable[int]]  # (phase, track, tiers, journal path) -> 0 finished or held, 1 stopped on a failure


def phase_of(track: str, tier: str) -> int:
    """The phase a tier of a track runs in (for the plan's phase column)."""
    return next(phase for phase, tracks in PHASES.items() if tier in tracks.get(track, []))


def parse_phases(raw: str) -> list[int]:
    try:
        chosen = sorted({int(part) for part in raw.split(",") if part.strip()})
    except ValueError:
        chosen = []
    if not chosen or any(n not in PHASES for n in chosen):
        raise SystemExit(f"--phases needs named phases from 1, 2, 3 (for example --phases 1,2,3); got {raw!r}.")
    return chosen


def next_ceiling(spent: float, balance: float, reserve: float, explicit: float = 0.0) -> float:
    """The shared ceiling for the phases still to run: what was spent so far plus the live balance minus the reserve (never negative); a number the operator gave is an upper limit on it."""
    usable = spent + max(0.0, balance - reserve)
    return min(usable, explicit) if explicit > 0 else usable


async def run_all(runner: Runner, phases: list[int], *, journal_dir: str, ledger: Ledger, go_on_after_stop: bool = False, before_phase: Callable[[int], Awaitable[None]] | None = None) -> int:
    """Run the chosen phases in order; a phase's tracks run at the same time. Returns 0 when everything chosen ran, 1 when it stopped at a failure."""
    log = os.path.join(journal_dir, "run-all.jsonl")
    journal.write(log, {"event": "start", "phases": phases, "ceiling": ledger.ceiling, "go_on_after_stop": go_on_after_stop})
    for phase in phases:
        tracks = PHASES[phase]
        if before_phase is not None:
            await before_phase(phase)  # the shared ceiling is read again from the live balance before every phase
        journal.write(log, {"event": "phase_start", "phase": phase, "tracks": tracks, "ceiling": round(ledger.ceiling, 2), "spent": round(ledger.spent, 2)})
        results = await asyncio.gather(*[runner(phase, track, tiers, os.path.join(journal_dir, f"phase{phase}-{track}.jsonl")) for track, tiers in tracks.items()], return_exceptions=True)
        codes = {track: (1 if isinstance(result, BaseException) else int(result)) for track, result in zip(tracks, results)}
        errors = {track: f"{type(result).__name__}: {str(result)[:200]}" for track, result in zip(tracks, results) if isinstance(result, BaseException)}
        failed = [track for track, code in codes.items() if code]
        journal.write(log, {"event": "phase_end", "phase": phase, "codes": codes, "errors": errors, "spent": round(ledger.spent, 2), "halted": ledger.halted})
        if ledger.halted:
            journal.write(log, {"event": "halted", "phase": phase, "why": ledger.halted})
            return 1
        if failed and not go_on_after_stop:
            journal.write(log, {"event": "stopped", "phase": phase, "why": f"track(s) {', '.join(failed)} stopped on a failure threshold; the later phases were NOT started"})
            return 1
    journal.write(log, {"event": "done", "spent": round(ledger.spent, 2)})
    return 0
