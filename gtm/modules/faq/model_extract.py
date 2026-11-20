"""The model-based question extractor behind the seam (meeting_extract.QuestionExtractor): one model call per call transcript, through the CRM's own Claude client and its ``ai_calls`` log (gtm.platform.ai), like the engagement and deal-cycle reads. Off by default: nothing calls a model until the switch is on.

Switch and cap live in the Marketing/event settings map (``settings.event_sweeps``), no migration: ``faq_model_extract_on`` ({"on": bool}, default off), ``faq_model_daily_cap_usd`` ({"value": 0.5}) and ``faq_model_name`` ({"value": "claude-haiku-5-5"}: Haiku 5.5 by default, or Sonnet 5.5; see model_usage). The cap counts everything this feature spent today, whichever model made the calls.
Privacy is upstream: ``meetings_source.read`` only builds a ParsedCall for external, account-mapped, non-ignored, Sales-workspace calls whose rep is not on the not-synced list, so a gated call never reaches this class. Here the outbound text has speaker names replaced by Client/Rep/Other, emails and phone numbers removed, and is capped. Only calls with speaker turns are sent (summary-only calls are not).
Never trusted: the reply is parsed as strict JSON, bad items are dropped, and every pair is cleaned afterwards by the shared filters. Any failure (no key, cap reached, timeout, API error, bad JSON) falls back to the rules for that call and records why.
A call already read is remembered for the lookback window (``faq_model_cache`` in the outreach state), so a daily run does not pay for the same transcript again with the same model (a changed model reads it afresh, so two models can be compared); a failed call is not remembered and is retried the next day.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import anthropic
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import meeting_extract as ex
from gtm.modules.faq import model_usage
from gtm.modules.faq import meeting_parse as mp
from gtm.modules.faq import model_prompt as prompt
from gtm.modules.faq import words
from gtm.modules.outreach import settings as outreach_settings
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform import ai

log = logging.getLogger(__name__)
FEATURE = "faq.meeting_extract"
SWITCH_KEY, CAP_KEY = "faq_model_extract_on", "faq_model_daily_cap_usd"
DEFAULT_CAP_USD = 0.50
MAX_CALLS_PER_RUN = 20  # a second ceiling beside the dollar cap
CACHE_KEY = "faq_model_cache"
KEEP_DAYS = 15  # a call is remembered a day longer than the 14-day lookback
TIMEOUT = 90.0
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d")
LABELS = {"ours": "Rep", "theirs": "Client"}
_URL = re.compile(r"https?://\S+|www\.\S+")


async def switch_on(session: AsyncSession) -> bool:
    return bool((((await load_settings(session)).event_sweeps or {}).get(SWITCH_KEY) or {}).get("on"))


async def daily_cap(session: AsyncSession) -> float:
    value = (((await load_settings(session)).event_sweeps or {}).get(CAP_KEY) or {}).get("value")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else DEFAULT_CAP_USD


async def model_name(session: AsyncSession) -> str:
    """The model id chosen in Settings, read at run time; the default when unset or not an allowed model."""
    return model_usage.from_settings((await load_settings(session)).event_sweeps)


async def set_settings(session: AsyncSession, on: bool | None, cap: float | None, model: str | None = None) -> None:
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    if on is not None:
        stored[SWITCH_KEY] = {"on": on}
    if cap is not None:
        stored[CAP_KEY] = {"value": round(cap, 4)}
    if model is not None:
        stored[model_usage.MODEL_KEY] = {"value": model_usage.resolve(model)}
    row.event_sweeps = stored


async def spent_today(session: AsyncSession) -> tuple[Decimal, int]:
    """(USD, calls) this extractor logged since midnight in ai_calls."""
    day = func.date_trunc("day", func.now())
    spent, calls = (await session.execute(select(func.coalesce(func.sum(ai.AiCall.cost_usd), 0), func.count()).where(ai.AiCall.feature == FEATURE, ai.AiCall.created_at >= day))).one()
    return Decimal(spent or 0), int(calls or 0)


def outbound(call: ex.ParsedCall) -> str:
    """The text that may leave the CRM: 'Client:' / 'Rep:' / 'Other:' lines (no names), no email, link or phone number, capped."""
    spoke = Counter(t.speaker for t in call.turns)
    lines = []
    for turn in call.turns:
        side = mp.side_of(turn.speaker, call.ours, call.theirs, call.has_outsider and spoke[turn.speaker] >= 2)
        text = _PHONE.sub("[phone]", _URL.sub("[link]", _EMAIL.sub("[email]", turn.text)))
        lines.append(f"{LABELS.get(side or '', 'Other')}: {text}")
    return "\n".join(lines)[: prompt.MAX_CHARS]


def parse(reply: str) -> list[tuple[str, str]] | None:
    """The pairs in a strict-JSON reply, or None when the reply is not the agreed shape. Items that are not two plain strings are dropped; markup and over-long text are refused."""
    start, end = reply.find("{"), reply.rfind("}")
    try:
        data = json.loads(reply[start : end + 1]) if 0 <= start < end else None
    except ValueError:
        return None
    items = data.get("pairs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    found = []
    for item in items[: prompt.MAX_PAIRS]:
        q, a = (item.get("question"), item.get("answer")) if isinstance(item, dict) else (None, None)
        if isinstance(q, str) and isinstance(a, str):
            q, a = " ".join(q.split()), " ".join(a.split())
            if words.MIN_ANSWER <= len(a) <= words.MAX_ANSWER and 10 <= len(q) <= words.MAX_QUESTION and "<" not in q + a:
                found.append((q, a))
    return found


class ModelRun:
    """One daily run's model state: the cap, what was spent, the cache, and the reasons calls fell back to rules. Built by ``start``."""

    def __init__(self, session: AsyncSession, now: datetime, cap: float, spent: Decimal, calls_today: int, cache: dict[str, Any], model: str = model_usage.DEFAULT_MODEL) -> None:
        self.session, self.now, self.cap, self.spent, self.calls_today, self.cache, self.model = session, now, cap, spent, calls_today, cache, model
        self.made = self.cached = 0  # model calls made, calls answered from the cache
        self.reasons: Counter[str] = Counter()

    @property
    def client(self) -> anthropic.AsyncAnthropic | None:
        return ai.claude_client()

    def note(self) -> str:
        """The plain per-source note: 'model: Sonnet 5.5, N calls, ~$X today, cap reached; rules used for 2 calls (bad json x2)'."""
        text = f"model: {model_usage.label(self.model)}, {self.made} calls, ~${self.spent:.4f} today" + (f", {self.cached} from memory" if self.cached else "")
        text += f", cap reached (${self.cap:.2f} a day)" if "cap reached" in self.reasons else ""
        used = sum(self.reasons.values())
        return text + (f"; rules used for {used} {'call' if used == 1 else 'calls'} ({', '.join(f'{why} x{n}' for why, n in self.reasons.items())})" if used else "")

    async def save(self) -> None:
        horizon = (self.now - timedelta(days=KEEP_DAYS)).date().isoformat()
        kept = {k: v for k, v in self.cache.items() if isinstance(v, dict) and str(v.get("day", "")) >= horizon}
        await outreach_settings.save_state(self.session, {CACHE_KEY: kept})


async def start(session: AsyncSession, now: datetime) -> ModelRun:
    spent, calls = await spent_today(session)
    cache = (await outreach_settings.state_of(session)).get(CACHE_KEY)
    return ModelRun(session, now, await daily_cap(session), spent, calls, dict(cache) if isinstance(cache, dict) else {}, await model_name(session))


class ModelExtractor:
    """One model call per transcript; falls back to the rules for a call whenever the model path can't answer."""

    method = "model"

    def __init__(self, run: ModelRun) -> None:
        self.run = run

    async def extract(self, call: ex.ParsedCall) -> list[ex.QAPair]:
        run = self.run
        if not call.turns or not call.has_outsider:
            return await self._rules(call, None)  # summary-only and no-outsider calls are never sent
        hit = run.cache.get(str(call.call))
        if isinstance(hit, dict) and hit.get("v") == prompt.PROMPT_VERSION and hit.get("m") == run.model and isinstance(hit.get("pairs"), list):
            run.cached += 1
            return self._pairs(call, [(p[0], p[1]) for p in hit["pairs"] if isinstance(p, list) and len(p) == 2])
        if run.client is None:
            return await self._rules(call, "not configured")
        if run.made >= MAX_CALLS_PER_RUN or run.spent >= Decimal(str(run.cap)):
            return await self._rules(call, "cap reached")
        if await ai.workspace_blocked(run.session):
            return await self._rules(call, "workspace AI budget used")
        reply = await self._ask(call)
        if isinstance(reply, str):
            return await self._rules(call, reply)
        pairs = parse(reply[0])
        if pairs is None:
            return await self._rules(call, "bad json")
        run.cache[str(call.call)] = {"day": run.now.date().isoformat(), "v": prompt.PROMPT_VERSION, "m": run.model, "pairs": [list(p) for p in pairs]}
        return self._pairs(call, pairs)

    def _pairs(self, call: ex.ParsedCall, pairs: list[tuple[str, str]]) -> list[ex.QAPair]:
        names = frozenset(w for t in call.turns for w in words.identity_words(t.speaker))
        return [ex.QAPair(q, a, call.call, names, method="model") for q, a in pairs]

    async def _rules(self, call: ex.ParsedCall, why: str | None) -> list[ex.QAPair]:
        if why:
            self.run.reasons[why] += 1
        return await ex.RulesExtractor().extract(call)

    async def _ask(self, call: ex.ParsedCall) -> tuple[str] | str:
        """(the reply text,) or a short reason it failed. The call and its cost are logged in ai_calls either way."""
        run, started = self.run, time.monotonic()
        model = run.model
        client = run.client
        assert client is not None
        ms = lambda: int((time.monotonic() - started) * 1000)  # noqa: E731
        try:
            reply = await asyncio.wait_for(client.messages.create(model=model, max_tokens=prompt.MAX_TOKENS, system=prompt.SYSTEM, messages=[{"role": "user", "content": prompt.user_message(outbound(call))}]), timeout=TIMEOUT)
        except TimeoutError:
            ai.log_call(run.session, user_id=None, feature=FEATURE, model=model, usage=None, latency_ms=ms(), outcome="timeout")
            return "timeout"
        except (anthropic.APIError, ai.AiBudgetReached) as error:
            log.warning("faq model extract failed: %s", error)
            ai.log_call(run.session, user_id=None, feature=FEATURE, model=model, usage=None, latency_ms=ms(), outcome="error", error=str(error)[:500])
            return "api error"
        run.spent += ai.log_call(run.session, user_id=None, feature=FEATURE, model=model, usage=reply.usage, latency_ms=ms(), outcome="ok")
        run.made += 1
        await run.session.flush()
        return ("".join(getattr(b, "text", "") for b in reply.content if getattr(b, "type", None) == "text"),)


__all__ = ["FEATURE", "ModelExtractor", "ModelRun", "outbound", "parse", "start", "switch_on"]
