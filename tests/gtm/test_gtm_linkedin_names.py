"""Tolerant name and company comparison for LinkedIn rows (Rakesh, 12 Nov 2026): small differences are forgiven, a different person never matches."""
from __future__ import annotations

import pytest

from gtm.modules.linkedin_send.names import company_corroborated, name_tokens, normalize_company, normalize_person_name, same_person_name


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Dana Lee", "dana lee"),
        ("  DANA   LEE ", "dana lee"),
        ("Dána Léé", "dana lee"),
        ("Dr. Dana Lee", "dana lee"),
        ("Prof Dana Lee", "dana lee"),
        ("Mrs. Dana Lee", "dana lee"),
        ("Dana Lee, MBA, PMP", "dana lee"),
        ("Dana Lee Jr.", "dana lee"),
        ("Dana Lee III", "dana lee"),
        ("Dana Lee PhD CPA", "dana lee"),
        ("Dana Lee 🚀", "dana lee"),
        ("✨ Dana 💼 Lee ✨", "dana lee"),
        ("Dana Lee (she/her)", "dana lee"),
        ("Dana Q. Lee", "dana q lee"),
        ("Dana Lee Q", "dana lee"),
        ("O'Neil-Smith, Dana", "o neil smith dana"),
        ("", ""),
        (None, ""),
    ],
)
def test_a_name_is_reduced_to_its_words(raw, clean):
    assert normalize_person_name(raw) == clean


@pytest.mark.parametrize(
    "other",
    [
        "dana lee", "DANA LEE", "Dána Lée", "Dr. Dana Lee", "Dana Marie Lee", "Dana M. Lee", "Dana Lee, MBA", "Dana Lee Jr", "Dana Lee III", "Dana Lee 🌟",
        "Prof. Dana Lee PhD", "D. Lee", "D Lee", "Dana  Lee (she/her)", "Dana Lee PMP CPA", "Ms Dana Lee",
    ],
)
def test_small_differences_are_the_same_person(other):
    assert same_person_name("Dana Lee", other)


@pytest.mark.parametrize(
    "other",
    [
        "Dana Li", "Dan Lee", "Dane Lee", "Dina Lee", "Lee Dana", "Dana", "Lee", "Dana Leeds", "Dana Marie", "Omar Lee", "Dara Lee", "Diana Lee", "", None, "Dana Lee-Smith",
        "E. Lee", "Sean Lee",
    ],
)
def test_a_different_name_is_never_the_same_person(other):
    assert not same_person_name("Dana Lee", other)


def test_an_initial_stands_for_a_first_name_only_when_it_is_the_right_letter():
    assert same_person_name("J. Smith", "James Smith") and same_person_name("James Smith", "J Smith") and same_person_name("J Smith", "J. Smith")
    assert not same_person_name("J. Smith", "Mary Smith")
    assert not same_person_name("Smith", "James Smith")  # a lone surname is nothing


def test_a_middle_name_or_initial_is_ignored_but_the_first_and_last_are_not():
    assert same_person_name("Anna Maria Garcia", "Anna Garcia") and same_person_name("Anna M. Garcia", "Anna Maria Garcia")
    assert not same_person_name("Anna Maria Garcia", "Maria Garcia")  # the first names differ: Anna / Maria


@pytest.mark.parametrize("short, long", [("Bob", "Robert"), ("Bill", "William"), ("Mike", "Michael"), ("Jim", "James"), ("Dave", "David"), ("Liz", "Elizabeth"), ("Tom", "Thomas"), ("Rob", "Robert")])
def test_nicknames_match_only_when_the_caller_asks(short, long):
    assert not same_person_name(f"{short} Wells", f"{long} Wells")
    assert same_person_name(f"{short} Wells", f"{long} Wells", allow_nicknames=True) and same_person_name(f"{long} Wells", f"{short} Wells", allow_nicknames=True)


def test_nicknames_are_a_short_list_and_never_cross_to_another_name():
    assert not same_person_name("Bob Wells", "William Wells", allow_nicknames=True)
    assert not same_person_name("Mike Wells", "Mark Wells", allow_nicknames=True)
    assert not same_person_name("Tim Wells", "Thomas Wells", allow_nicknames=True)
    assert not same_person_name("Sue Wells", "Susan Wells", allow_nicknames=True)  # not on the list: not guessed


def test_the_last_name_must_agree_even_with_nicknames():
    assert not same_person_name("Bob Wells", "Robert Welch", allow_nicknames=True)


@pytest.mark.parametrize(
    ("account", "headline", "expected"),
    [
        ("Acme Payroll", "VP Services at Acme Payroll", True),
        ("Acme Payroll, Inc.", "VP Services at Acme Payroll", True),
        ("Acme Payroll", "VP Services at ACME PAYROLL LLC", True),
        ("Acme Payroll Ltd", "Head of PS | Acme Payroll • Ex-Oracle", True),
        ("Acme Payroll", "VP at Acme", False),
        ("Acme", "VP at Acme Payroll", True),  # the whole word is there
        ("Acme", "VP at Acmeville", False),
        ("Acme Payroll", "VP at Payroll Acme", False),
        ("Acme Payroll", "", False),
        ("", "VP at Acme Payroll", False),
        (None, None, False),
        ("Café Corp", "Barista at Cafe", True),
        ("R&D Labs", "Engineer at R and D Labs", True),
    ],
)
def test_the_company_is_corroborated_only_by_its_whole_name_in_the_headline(account, headline, expected):
    assert company_corroborated(account, headline) is expected


def test_company_suffixes_are_ignored_but_a_name_made_only_of_one_is_kept():
    assert normalize_company("Acme Payroll, Inc.") == normalize_company("ACME PAYROLL LLC") == "acme payroll"
    assert normalize_company("Corp") == "corp"
    assert name_tokens("Dana Lee") == ["dana", "lee"]
