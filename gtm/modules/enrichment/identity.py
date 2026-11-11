"""Is what Apollo returned this person? (Rakesh, 10 Nov.) Pure rules, no database.

Identity: the surname must match (case, accents, hyphen and space, suffixes like Jr ignored; a surname that is only an initial matches one that starts with it, weakly), and the first name must match, be a short form or nickname of ours (Bob and Robert), or be
only an initial that matches. Anything else is a mismatch and nothing from that match is used. A match on an initial only, or with no surname on our side, is weak.

An email's domain is not a block when the identity is strong (sister and parent companies are common): it is written and flagged other-domain for review. When the identity is weak, the
email must be at the account's own domain or an alias. Its local part must not be a role (info@, sales@) and should fit a usual pattern; one that does not is written but flagged
unusual-address. A phone and a LinkedIn address follow the identity alone.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

STRONG, WEAK, MISMATCH = "strong", "weak", "mismatch"
_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v", "phd", "md", "esq", "cpa", "mba"}
# Each group is one name and its short forms. A name belongs to every group it appears in (Chris, for instance, is short for two).
_NICKNAMES = [
    "robert rob bob bobby robbie bert", "michael mike mikey mick mickey", "elizabeth liz lizzie beth betty eliza lisa liza libby", "william will bill billy willy liam", "james jim jimmy jamie",
    "joseph joe joey", "thomas tom tommy", "david dave davey", "daniel dan danny", "steven stephen steve stevie", "christopher chris", "christina christine chris tina chrissy", "matthew matt matty",
    "nicholas nick nicky", "anthony tony", "andrew andy drew", "benjamin ben benny benji", "samuel sam sammy", "samantha sam sammy", "katherine catherine kate katie kathy kat cathy kitty",
    "jennifer jen jenny jenn", "susan sue susie suzie", "patrick pat paddy", "patricia pat patty trish tricia", "richard rick ricky rich dick richie", "edward ed eddie ted teddy ned",
    "frederick fred freddie fritz", "gregory greg", "jeffrey jeff", "kenneth ken kenny", "lawrence laurence larry", "peter pete", "philip phillip phil", "ronald ron ronnie", "sandra sandy",
    "timothy tim timmy", "vincent vince vinny", "zachary zach zack", "abigail abby abbie", "rebecca becky becca", "deborah debra deb debbie", "margaret maggie meg peggy marge", "amanda mandy",
    "nathan nate", "nathaniel nate nat", "joshua josh", "jonathan jon john johnny", "john jon johnny jack", "alexander alex al xander", "alexandra alex alexa sandra", "victoria vicky vicki tori",
    "jacqueline jackie jacqui", "rachel rachelle rach", "theodore ted theo", "charles charlie chuck chas", "henry hank harry", "francis frank frankie", "raymond ray", "stanley stan", "walter walt wally",
    "douglas doug", "gerald gerry jerry", "ronald ron", "harold harry hal", "eugene gene", "allen allan al", "albert al bert", "arthur art", "leonard leo len lenny", "kimberly kim kimmy",
    "stephanie steph stephie", "melissa mel missy", "michelle shelly mich", "danielle dani dannie", "gabrielle gabby gabi", "isabella isabel bella izzy", "natalie nat", "olivia liv livvy",
    "caroline carrie caro", "pamela pam", "barbara barb barbie babs", "cynthia cindy", "dorothy dot dottie dolly", "jessica jess jessie", "rachel rach", "rachelle rach shelly",
]
_GROUPS: dict[str, set[str]] = {}
for _line in _NICKNAMES:
    _names = set(_line.split())
    for _name in _names:
        _GROUPS.setdefault(_name, set()).update(_names)

ROLE_LOCAL_PARTS = frozenset({
    "info", "sales", "careers", "career", "hello", "hi", "contact", "contactus", "support", "help", "admin", "administrator", "hr", "jobs", "job", "team", "office", "marketing", "press", "media",
    "billing", "accounts", "accounting", "finance", "legal", "enquiries", "enquiry", "inquiries", "inquiry", "noreply", "no-reply", "donotreply", "mail", "service", "services", "recruiting",
    "recruitment", "talent", "hiring", "careers", "general", "reception", "webmaster", "postmaster", "feedback", "orders", "customerservice", "partnerships", "partners", "events", "news",
})  # fmt: skip


def _ascii(value: Any) -> str:
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()


def last_tokens(value: Any) -> list[str]:
    """A surname as its words, with accents, case, punctuation and suffixes like Jr removed."""
    words = [word for word in re.split(r"[^a-z]+", _ascii(value)) if word]
    return [word for word in words if word not in _SUFFIXES] or words


def first_word(value: Any) -> str:
    words = [word for word in re.split(r"[^a-z]+", _ascii(value)) if word]
    return words[0] if words else ""


def _last_matches(ours: list[str], theirs: list[str]) -> bool:
    if "".join(ours) == "".join(theirs):
        return True
    # One has more of the name than the other (Smith-Jones and Smith): they agree if every word of the shorter is in the longer, and it is a real word.
    short, long_ = (ours, theirs) if len(ours) <= len(theirs) else (theirs, ours)
    return len(short) < len(long_) and all(word in long_ for word in short) and any(len(word) >= 3 for word in short)


def _first_matches(ours: str, theirs: str) -> str | None:
    """strong when equal or a nickname of each other, weak when one is only an initial that matches, None otherwise."""
    if ours == theirs or theirs in _GROUPS.get(ours, ()):
        return STRONG
    if (len(ours) == 1 or len(theirs) == 1) and ours[:1] == theirs[:1]:
        return WEAK
    return None


def assess(our_first: Any, our_last: Any, their_first: Any, their_last: Any) -> str:
    """strong, weak or mismatch. Nothing at all from Apollo about the name is weak: it can't be checked."""
    mine_first, mine_last = first_word(our_first), last_tokens(our_last)
    first, last = first_word(their_first), last_tokens(their_last)
    if not first and not last:
        return WEAK
    initial = False
    if last and mine_last and not _last_matches(mine_last, last):
        # A surname that is only an initial ("Stephanie L.") matches a surname that starts with it, but only weakly.
        if (len(mine_last) == 1 and len(mine_last[0]) == 1 and last[0][:1] == mine_last[0]) or (len(last) == 1 and len(last[0]) == 1 and mine_last[0][:1] == last[0]):
            initial = True
        else:
            return MISMATCH
    level = STRONG
    if first and mine_first:
        found = _first_matches(mine_first, first)
        if found is None:
            return MISMATCH
        level = found
    if not last or not mine_last or initial:
        level = WEAK
    return level


def _candidates(first: str, last: str, middle: str = "") -> set[str]:
    fi, li = first[:1], last[:1]
    seps = ("", ".", "_", "-")
    out = {first, last}
    pairs = [(first, last), (fi, last), (first, li), (last, first), (li, first), (last, fi)]
    for left, right in pairs:
        if left and right:
            out.update(f"{left}{sep}{right}" for sep in seps)
    if middle:
        out.update(f"{first}{sep}{middle}{sep2}{last}" for sep in seps for sep2 in seps)
        out.update(f"{fi}{sep}{middle}{sep2}{last}" for sep in seps for sep2 in seps)
    return {item for item in out if item}


def email_kind(email: str, *names: tuple[Any, Any]) -> str:
    """role (never written), pattern (a usual address for one of these names) or unusual."""
    local = _ascii(email.rsplit("@", 1)[0]).split("+", 1)[0]
    bare = re.sub(r"\d+", "", local)
    if bare in ROLE_LOCAL_PARTS or re.sub(r"[._-]", "", bare) in ROLE_LOCAL_PARTS:
        return "role"
    for first_name, last_name in names:
        first, last = first_word(first_name), "".join(last_tokens(last_name))
        if not first or not last:
            continue
        # A middle initial may sit between the two; every nickname of the first name is a first name too.
        firsts = {first, *_GROUPS.get(first, ())}
        for each in firsts:
            if bare in _candidates(each, last) or any(bare in _candidates(each, last, middle) for middle in "abcdefghijklmnopqrstuvwxyz"):
                return "pattern"
    return "unusual"
