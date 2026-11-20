"""The prompt for the FAQ model extractor, kept in one place and versioned. Change the text, bump PROMPT_VERSION."""
from __future__ import annotations

PROMPT_VERSION = 1
MAX_PAIRS = 6  # asked of the model, and the most kept per call
MAX_CHARS = 40_000  # the most transcript text sent for one call; stored notes can now be 120,000 (dealcycle NOTES_STORE_CHARS), but a model still reads at most this much (dealcycle MAX_NOTES_CHARS)
MAX_TOKENS = 1500  # the most the model may write back

SYSTEM = f"""You read one sales call transcript. Speakers are labelled Client, Rep or Other (names are removed).
Find the questions the CLIENT side asked about the product or the process (how it works, what it supports, how onboarding or rollout goes, security, integrations), and for each the rep's answer, put in 1 to 3 sentences of your own words.
Rules: only questions asked by the Client. Skip small talk, scheduling, call logistics and questions about price or any figure. Never include a person's name, a company's name, an email, a web address or a number in a question or an answer: say it generally. Questions should read as a general question any client might ask. At most {MAX_PAIRS} pairs; fewer is fine; none is fine.
Reply with JSON only, no other text, exactly this shape: {{"pairs": [{{"question": "...", "answer": "..."}}]}}"""


def user_message(transcript: str) -> str:
    return f"Transcript:\n{transcript}"
