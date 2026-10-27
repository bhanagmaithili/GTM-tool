"""
Claude client wrapper with explicit model tiers.

Single-responsibility wrapper around Anthropic's async SDK. Each call site
names its tier — "simple" (CLAUDE_MODEL_SIMPLE), "standard" or "complex" — so
cheap tasks (persona classification) don't burn the big model and heavy tasks
can ask for it. The tier used to be guessed from the prompt: max_tokens >= 650
or a word like "analysis" anywhere in the text picked Opus, which then ran
under the same 40 s cap as everything else and often timed out into a silent
None. Each tier now gets a timeout sized to it, and timeouts are logged.

Mock mode: returns None when no Claude API key is configured — services
must handle None and skip cleanly rather than crashing.
"""
import asyncio
import logging
from typing import Any, Literal, Optional

from app.clients.lifecycle import closing_client
from app.config import settings

logger = logging.getLogger(__name__)

ModelTier = Literal["simple", "standard", "complex"]

# Seconds per request, by tier: long enough for the tier's model to write a
# full answer, short enough that a stuck call doesn't pin a request/worker.
TIER_TIMEOUT_SECONDS: dict[str, float] = {"simple": 30.0, "standard": 60.0, "complex": 120.0}


def _tier_models() -> dict[str, str]:
    return {
        "simple": settings.CLAUDE_MODEL_SIMPLE,
        "standard": settings.CLAUDE_MODEL_STANDARD,
        "complex": settings.CLAUDE_MODEL_COMPLEX,
    }


def resolve_model(tier: str, model_override: Optional[str] = None) -> tuple[str, str, float]:
    """(model, effective tier, timeout) for a call.

    An unknown tier is treated as "standard". A ``model_override`` that is one
    of the configured tier models gets that tier's timeout.
    """
    tier = tier if tier in TIER_TIMEOUT_SECONDS else "standard"
    models = _tier_models()
    if model_override:
        for name, configured in models.items():
            if model_override == configured:
                tier = name
                break
        return model_override, tier, TIER_TIMEOUT_SECONDS[tier]
    return models[tier], tier, TIER_TIMEOUT_SECONDS[tier]


def _caller() -> str:
    """The feature asking for a completion, from its module ("app.services.pre_meeting_intel" → "pre_meeting_intel")."""
    import sys

    frame = sys._getframe(2)
    while frame and frame.f_globals.get("__name__") == __name__:
        frame = frame.f_back
    return (frame.f_globals.get("__name__", "crm") if frame else "crm").rsplit(".", 1)[-1][:40]


class ClaudeClient:
    def __init__(self) -> None:
        self.api_key = settings.claude_api_key
        self.mock = not self.api_key

    def _get_client(self):
        from app.clients.ai_audit import audited_anthropic

        # Each call is logged under the module that asked for it (Settings → AI usage).
        return audited_anthropic(_caller(), api_key=self.api_key)

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 500,
        model_override: Optional[str] = None,
        *,
        tier: ModelTier = "standard",
    ) -> Optional[str]:
        """Single-turn completion. Returns None in mock mode or on failure.

        ``tier`` picks the model and the timeout; ``model_override`` pins a
        specific model instead.
        """
        if self.mock:
            return None

        model, tier, timeout = resolve_model(tier, model_override)
        try:
            async with closing_client(self._get_client()) as client:
                response = await asyncio.wait_for(
                    client.messages.create(
                        model=model,
                        max_tokens=max_tokens,
                        system=system,
                        messages=[{"role": "user", "content": user}],
                    ),
                    timeout=timeout,
                )
            text_blocks = [block.text for block in response.content if getattr(block, "type", None) == "text"]
            content = "\n".join(text_blocks).strip() if text_blocks else ""
            return content or None
        except asyncio.TimeoutError:
            # An empty TimeoutError used to log as just "Claude call failed: ".
            logger.warning("Claude %s-tier call (%s) timed out after %.0fs", tier, model, timeout)
            return None
        except Exception as e:
            logger.error("Claude %s-tier call (%s) failed: %s", tier, model, e)
            return None

    async def complete_structured(
        self,
        *,
        system: str,
        user: str,
        tool_name: str,
        tool_description: str,
        input_schema: dict[str, Any],
        max_tokens: int = 800,
        model_override: Optional[str] = None,
        tier: ModelTier = "standard",
    ) -> Optional[dict[str, Any]]:
        """Single-turn structured extraction via Claude tool use.

        ``tier`` picks the model and the timeout; ``model_override`` pins a
        specific model instead.
        """
        if self.mock:
            return None

        model, tier, timeout = resolve_model(tier, model_override)
        try:
            async with closing_client(self._get_client()) as client:
                response = await asyncio.wait_for(
                    client.messages.create(
                        model=model,
                        max_tokens=max_tokens,
                        system=system,
                        messages=[{"role": "user", "content": user}],
                        tools=[
                            {
                                "name": tool_name,
                                "description": tool_description,
                                "input_schema": input_schema,
                            }
                        ],
                        tool_choice={"type": "tool", "name": tool_name},
                    ),
                    timeout=timeout,
                )
            for block in response.content:
                if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == tool_name:
                    payload = getattr(block, "input", None)
                    if isinstance(payload, dict):
                        return payload
            return None
        except asyncio.TimeoutError:
            logger.warning("Claude %s-tier structured call (%s) timed out after %.0fs", tier, model, timeout)
            return None
        except Exception as e:
            logger.error("Claude %s-tier structured call (%s) failed: %s", tier, model, e)
            return None

    async def classify_persona(self, title: str, company_context: str = "") -> Optional[str]:
        """AI-powered persona classification when title keywords are ambiguous."""
        if self.mock:
            return None

        system = (
            "You are a B2B sales expert. Classify the job title into exactly one of: "
            "economic_buyer, champion, technical_evaluator, unknown. "
            "Respond with only the classification word, nothing else."
        )
        user = f"Job title: {title}\nCompany context: {company_context}"
        return await self.complete(system, user, max_tokens=10, tier="simple")

    async def summarise_account(self, company_name: str, news_signals: list, tech_stack: dict) -> Optional[str]:
        """Generate a pre-meeting account intelligence summary."""
        if self.mock:
            return None

        news_text = "\n".join(f"- {a['title']}" for a in news_signals[:5]) or "No recent news."
        tech_text = ", ".join(f"{k}: {v}" for k, v in (tech_stack or {}).items()) or "Unknown"

        system = "You are a sales intelligence analyst. Write a concise 3-bullet account brief for a sales rep going into a first meeting."
        user = (
            f"Company: {company_name}\n"
            f"Recent news:\n{news_text}\n"
            f"Tech stack: {tech_text}\n"
            "Write 3 bullet points covering: key business context, buying signals, and suggested conversation angle."
        )
        return await self.complete(system, user, max_tokens=300, tier="standard")

    async def resolve_domain(
        self,
        company_name: str,
        industry: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Optional[str]:
        """Infer the most likely website domain for a company."""
        if self.mock:
            return None

        context_parts = [f"Company name: {company_name}"]
        if industry:
            context_parts.append(f"Industry: {industry}")
        if description:
            context_parts.append(f"Description: {description[:300]}")

        system = (
            "You are a B2B sales researcher. Given a company name and optional metadata, "
            "return the most likely primary website domain (e.g. 'acmecorp.com'). "
            "Rules: respond with ONLY the bare domain — no https://, no www, no path, no punctuation. "
            "If you are not confident (>80%) in the answer, respond with exactly: null"
        )
        user = "\n".join(context_parts)
        result = await self.complete(system, user, max_tokens=30, tier="standard")

        if not result or result.strip().lower() in ("null", "none", "unknown", ""):
            return None

        domain = result.strip().lower()
        for prefix in ("https://", "http://", "www."):
            if domain.startswith(prefix):
                domain = domain[len(prefix):]
        domain = domain.split("/")[0].strip()

        if "." not in domain or len(domain) > 100:
            return None

        return domain

    async def draft_followup_email(self, contact_name: str, company_name: str, meeting_summary: str) -> Optional[str]:
        """Draft a post-meeting follow-up email."""
        if self.mock:
            return None

        system = "You are a senior enterprise sales rep. Write professional, concise follow-up emails."
        user = (
            f"Write a follow-up email to {contact_name} at {company_name}.\n"
            f"Meeting summary: {meeting_summary}\n"
            "Include: thank you, key takeaways (2-3 bullets), agreed next steps, and a soft CTA."
        )
        return await self.complete(system, user, max_tokens=400, tier="standard")
