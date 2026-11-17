"""The standard sequence for each live content channel (X-5). Constants only: no person is named here.

``piece_kind`` is always one of the kinds the Suggested chains know (gtm/modules/content/suggested.py TEMPLATES), so who approves a piece comes from the chain for that kind.
A channel with a parked status on the 52-channel list has no template. The steps are the S1 kinds only; a Draft step has no agent unless the template names one (Blog articles: the content pipeline), and even then it is set only while Rakesh's agent switch is on.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from gtm.modules.content.suggested import TEMPLATES as CHAIN_KINDS


@dataclass(frozen=True)
class Step:
    kind: str
    label: str
    offset_days: int
    agent: str | None = None  # the Studio agent that drafts this step once Rakesh's agent switch is on ("pipeline" = the content pipeline: approved facts and the Checker); a template leaves it None unless the channel is built for it


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    channel: str
    piece_kind: str
    rhythm: str  # weekly | monthly | custom
    interval_days: int | None = None
    steps: tuple[Step, ...] = field(default_factory=tuple)
    note: str | None = None


def _steps(draft: str = "Draft", publish: str = "Publish and mark as posted", agent: str | None = None) -> tuple[Step, ...]:
    return (Step("theme_request", "Give the theme", 0), Step("agent", draft, 1, agent), Step("review", "Review", 3), Step("approve", "Approve", 4), Step("publish", publish, 5))


ALL: tuple[Template, ...] = (
    Template("pillar_pages", "Pillar pages", "Pillar pages", "page", "custom", 14, _steps("Draft the page")),
    Template("comparison_pages", "Comparison pages", "Comparison pages", "comparison_page", "monthly", None, _steps("Draft the comparison")),
    Template("blog_articles", "Blog articles", "Blog articles", "article", "weekly", None, _steps("Draft the article", agent="pipeline"), "The article is drafted by the content pipeline (approved facts, Checker) only while agent drafting is switched on; until then a person writes the Draft step."),
    Template("ai_answers", "AI answers (AEO)", "AI answers (AEO)", "article", "monthly", None, _steps("Draft the answer page")),
    Template("linkedin_company", "LinkedIn company page", "LinkedIn company page", "post", "weekly", None, _steps("Draft the post")),
    Template("linkedin_founder", "LinkedIn founder and leader posts", "LinkedIn founder and leader posts", "founder_post", "weekly", None, _steps("Draft the post"), "The byline check comes from the founder-post chain."),
    Template("newsletter", "Newsletter", "Newsletter", "newsletter", "custom", 14, _steps("Draft the issue")),
    Template("youtube", "YouTube", "YouTube", "video", "custom", 14, _steps("Draft the script", "Publish the video and mark as posted")),
    Template("review_sites", "Review sites (G2, Capterra, Gartner)", "Review sites", "listing", "monthly", None, _steps("Draft the listing update")),
    Template("partner_directories", "Partner directories and marketplaces", "Partner directories and marketplaces", "listing", "monthly", None, _steps("Draft the listing update"), "Marketing side only: the Partnerships owner step is held."),
    Template("analysts_pr", "Analysts and PR", "Analysts and PR", "pitch", "monthly", None, _steps("Draft the pitch")),
    Template("case_studies", "Case studies", "Case studies", "case_study", "monthly", None, _steps("Draft the case study")),
)
BY_KEY = {t.key: t for t in ALL}


def problems() -> list[str]:
    """What is wrong with the constants (empty when fine): used by the tests and cheap to call."""
    out = []
    for t in ALL:
        if t.piece_kind not in CHAIN_KINDS:
            out.append(f"{t.key}: piece kind {t.piece_kind} has no suggested chain")
        if t.rhythm == "custom" and not t.interval_days:
            out.append(f"{t.key}: a custom rhythm needs its days")
        if {s.kind for s in t.steps} - {"theme_request", "agent", "review", "approve", "publish"}:
            out.append(f"{t.key}: a step kind is not available")
    if len(BY_KEY) != len(ALL):
        out.append("duplicate template keys")
    return out
