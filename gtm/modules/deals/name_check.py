"""Does a deal's name fit its account? Asked of every deal, so a mistaken rename or a deal on the wrong account gets seen.

A deal is usually named after its company, with something added ("Acme - Beacon", "Acme | Support", "Acme (Phase 2)")
or cut short ("Acme" on "Acme Holdings"), so this only looks for no trace of the account in the name. It means "have a
look", never "wrong": a product or a person can be a fair name for a deal, which is why someone can say it's right.
"""
from __future__ import annotations

import re
import uuid
from difflib import SequenceMatcher

# Words that say nothing about which company this is.
_PLAIN = frozenset({
    "a", "ai", "an", "and", "beacon", "co", "com", "company", "consulting", "corp", "corporation", "deal", "for", "global",
    "group", "holdings", "hr", "inc", "india", "international", "io", "lab", "labs", "limited", "llc", "ltd", "net", "new",
    "of", "pvt", "service", "services", "software", "solutions", "systems", "tech", "technologies", "technology", "the",
})  # fmt: skip
_CLOSE_ENOUGH = 0.8  # "Phneom" on "Phenom": a typo is the rep's to fix, but it isn't the wrong company.
_LONGEST_SHORT_NAME = 6


def _words(text: str) -> list[str]:
    # "I.D. Systems" is one word and then another, not three.
    return re.findall(r"[a-z0-9]+", text.lower().replace(".", ""))


def _telling(words: list[str]) -> list[str]:
    return [word for word in words if word not in _PLAIN and len(word) > 1]


def _shortens(short: str, full: str) -> bool:
    """ "CSOD" for "cornerstoneondemand": its letters in order, from the first."""
    if not short or short[0] != full[0]:
        return False
    remaining = iter(full)
    return all(letter in remaining for letter in short)


def name_fits_account(name: str, account_name: str) -> bool:
    deal_words, account_words = _words(name), _words(account_name)
    if not deal_words or not account_words:
        return True
    deal_all, account_all = "".join(deal_words), "".join(account_words)
    if deal_all in account_all or account_all in deal_all:
        return True
    deal_telling, account_telling = _telling(deal_words), _telling(account_words)
    if not deal_telling or not account_telling:
        return True
    if any(word in account_all for word in deal_telling if len(word) > 2) or any(word in deal_all for word in account_telling if len(word) > 2):
        return True
    if any(SequenceMatcher(None, ours, theirs).ratio() >= _CLOSE_ENOUGH for ours in deal_telling for theirs in account_telling):
        return True
    return len(deal_telling) == 1 and len(deal_telling[0]) <= _LONGEST_SHORT_NAME and _shortens(deal_telling[0], account_all)


def confirmation_of(name: str, company_id: uuid.UUID | None) -> str:
    """What someone said was right. It's kept with the name and the account, so changing either asks again."""
    return f"{company_id}:{name.strip().lower()}"


def needs_a_look(name: str, account_name: str | None, company_id: uuid.UUID | None, confirmed: str | None) -> bool:
    if not account_name or confirmed == confirmation_of(name, company_id):
        return False
    return not name_fits_account(name, account_name)
