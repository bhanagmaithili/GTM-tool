"""Studio's Live prompts read EXACT shapes. These tests pin the key names of the three lists (approved_facts, client_permissions, source_library), the use of each permission kind, a missing flag counting as false and an unlisted client being absent."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.client_facts.schemas import StudioFact
from gtm.modules.content_sequences import studio_shapes as shapes

ACCOUNT, OTHER = uuid.uuid4(), uuid.uuid4()
LABELS = {ACCOUNT: "Encore Co", OTHER: "a customer"}
label = LABELS.__getitem__


def _permission(kind, *, account=ACCOUNT, status="granted", expires=None, scope=None):
    return Permission(id=uuid.uuid4(), account_id=account, kind=kind, status=status, scope=scope, expires_on=expires)


def _fact(claim="Encore went live in 4 weeks", value="4 weeks", url="https://mail.example/t/9"):
    return StudioFact(id=uuid.uuid4(), customer="Encore Co", named=True, kind="number", claim=claim, value=value, source_url=url, confirmed=True, label="Confirmed", expires_on=None)  # type: ignore[arg-type]


def test_the_key_names_are_exactly_the_ones_the_prompts_read():
    assert shapes.FACT_KEYS == ("fact_id", "text", "source_id")
    assert shapes.PERMISSION_KEYS == ("client", "name_ok", "quote_ok", "numbers_ok", "logo_ok", "notes")
    assert shapes.SOURCE_KEYS == ("source_id", "title", "type", "summary", "url")
    fact = _fact()
    [one] = shapes.approved_facts([fact])
    assert tuple(one) == shapes.FACT_KEYS and one["fact_id"] == str(fact.id) and one["source_id"] == shapes.fact_source_id(fact.id)
    permission = _permission("case_study", scope="Name and numbers")
    [client] = shapes.client_permissions([permission], label, lambda _: False)
    assert tuple(client) == shapes.PERMISSION_KEYS
    assert all(isinstance(client[k], bool) for k in ("name_ok", "quote_ok", "numbers_ok", "logo_ok")) and isinstance(client["notes"], str)
    library = shapes.source_library([fact], [permission], label)
    assert [tuple(e) for e in library] == [shapes.SOURCE_KEYS, shapes.SOURCE_KEYS] and all(isinstance(v, str) for e in library for v in e.values())
    assert [e["type"] for e in library] == ["approved_fact", "client_permission"]
    assert one["source_id"] == library[0]["source_id"], "a fact's source_id points at its library entry"


def test_each_permission_kind_allows_only_the_uses_it_covers():
    def flags(kind):
        [entry] = shapes.client_permissions([_permission(kind)], label, lambda _: False) or [None]
        return entry and {k: entry[k] for k in ("name_ok", "quote_ok", "numbers_ok", "logo_ok")}

    assert flags("case_study") == {"name_ok": True, "quote_ok": True, "numbers_ok": True, "logo_ok": False}
    assert flags("quote") == {"name_ok": False, "quote_ok": True, "numbers_ok": False, "logo_ok": False}
    assert flags("logo") == {"name_ok": False, "quote_ok": False, "numbers_ok": False, "logo_ok": True}
    assert flags("reference") == {"name_ok": True, "quote_ok": False, "numbers_ok": False, "logo_ok": False}
    assert flags("other") is None  # nothing it allows: the client is not listed


def test_only_a_permission_in_force_sets_a_flag_and_an_unlisted_client_is_absent():
    gone = [_permission("logo", status="requested"), _permission("quote", status="declined"), _permission("case_study", status="withdrawn"), _permission("case_study", expires=date.today() - timedelta(days=1))]
    assert shapes.client_permissions(gone, label, lambda _: False) == []
    mixed = [_permission("quote", scope="Quote on onboarding"), _permission("logo", expires=date.today() + timedelta(days=30)), _permission("case_study", account=OTHER)]
    got = {c["client"]: c for c in shapes.client_permissions(mixed, label, lambda _: False)}
    assert set(got) == {"Encore Co", "a customer"} and got["Encore Co"]["logo_ok"] is True and got["Encore Co"]["quote_ok"] is True and got["Encore Co"]["numbers_ok"] is False
    assert got["Encore Co"]["notes"] == "Quote on onboarding"
    assert len(shapes.source_library([], gone, label)) == 0, "only permissions in force go into the library"


def test_an_anonymised_client_never_has_name_ok_true():
    [entry] = shapes.client_permissions([_permission("case_study", account=OTHER)], label, lambda account: account == OTHER)
    assert entry["client"] == "a customer" and entry["name_ok"] is False and entry["quote_ok"] is True and entry["numbers_ok"] is True


def test_a_fact_without_a_source_has_an_empty_url_not_a_missing_key():
    [entry] = shapes.source_library([_fact(url=None, value=None)], [], label)
    assert entry["url"] == "" and entry["summary"] == "Encore went live in 4 weeks"


def _fact_for(customer, *, named=True):
    return StudioFact(id=uuid.uuid4(), customer=customer, named=named, kind="number", claim="Went live in 4 weeks", value=None, source_url=None, confirmed=True, label="Confirmed", expires_on=None)  # type: ignore[arg-type]


def test_a_named_client_with_an_approved_fact_and_no_permission_has_numbers_ok_only():
    fact = _fact_for("Encore Co")
    [entry] = shapes.client_permissions([], label, lambda _: False, [fact], lambda _: ACCOUNT)
    assert entry == {"client": "Encore Co", "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}


def test_an_anonymised_client_with_an_approved_fact_is_listed_under_its_stand_in_with_numbers_ok_and_no_name():
    fact = _fact_for("a customer", named=False)
    [entry] = shapes.client_permissions([_permission("case_study", account=OTHER, scope="Quote them")], label, lambda a: a == OTHER, [fact], lambda _: OTHER)
    assert entry["client"] == "a customer" and entry["numbers_ok"] is True and entry["name_ok"] is False and entry["quote_ok"] is True
    [typed] = shapes.client_permissions([], label, lambda _: False, [fact], None)  # a fact about a typed customer name
    assert typed == {"client": "a customer", "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}
    assert "Encore" not in str([entry, typed])


def test_a_permission_without_a_fact_keeps_the_plain_mapping():
    assert shapes.client_permissions([_permission("quote")], label, lambda _: False, [], lambda _: None) == [{"client": "Encore Co", "name_ok": False, "quote_ok": True, "numbers_ok": False, "logo_ok": False, "notes": ""}]
    assert shapes.client_permissions([_permission("other")], label, lambda _: False, [], lambda _: None) == []


def test_two_anonymised_clients_with_the_same_stand_in_stay_two_entries_with_their_own_flags():
    third = uuid.uuid4()
    owners = {}
    one, two = _fact_for("a customer", named=False), _fact_for("a customer", named=False)
    owners[one.id], owners[two.id] = OTHER, third
    labels = {OTHER: "a customer", third: "a customer"}
    found = [_permission("logo", account=third), _permission("quote", account=OTHER)]
    got = shapes.client_permissions(found, labels.__getitem__, lambda _: True, [one, two], lambda f: owners[f.id])
    assert len(got) == 2 and all(e["client"] == "a customer" and e["numbers_ok"] and not e["name_ok"] for e in got)
    assert sorted((e["logo_ok"], e["quote_ok"]) for e in got) == [(False, True), (True, False)], "flags are not merged between the two"


def test_claims_audit_inputs_has_exactly_these_keys_and_leaves_the_three_lists_alone():
    assert shapes.AUDIT_FACT_KEYS == ("fact_id", "expires_on", "approved_wording", "display_name")
    assert shapes.AUDIT_PERMISSION_KEYS == ("client", "display_name", "named")
    named = _fact_for("Encore Co")
    hidden = StudioFact(id=uuid.uuid4(), customer="a UK payroll provider", named=False, kind="number", claim="Cut setup to 4 weeks", value="4 weeks", source_url=None, confirmed=True, label="Confirmed", expires_on=date(2027, 1, 31))  # type: ignore[arg-type]
    permissions = shapes.client_permissions([], label, lambda _: False, [named, hidden], None)
    before = (shapes.approved_facts([named, hidden]), permissions)
    out = shapes.claims_audit_inputs([named, hidden], permissions, {"a UK payroll provider"})
    assert set(out) == {"facts", "permissions"} and all(tuple(f) == shapes.AUDIT_FACT_KEYS for f in out["facts"]) and all(tuple(p) == shapes.AUDIT_PERMISSION_KEYS for p in out["permissions"])
    assert [f["fact_id"] for f in out["facts"]] == [f["fact_id"] for f in before[0]], "the same facts, same ids"
    assert out["facts"][0]["expires_on"] is None and out["facts"][1]["expires_on"] == "2027-01-31"
    assert out["facts"][1] == {"fact_id": str(hidden.id), "expires_on": "2027-01-31", "approved_wording": "Cut setup to 4 weeks (4 weeks)", "display_name": "a UK payroll provider"}
    assert [(p["client"], p["display_name"], p["named"]) for p in out["permissions"]] == [("Encore Co", "Encore Co", True), ("a UK payroll provider", "a UK payroll provider", False)]
    assert (shapes.approved_facts([named, hidden]), permissions) == before, "the three lists are unchanged by building the audit key"
    assert tuple(before[0][0]) == shapes.FACT_KEYS and all(tuple(p) == shapes.PERMISSION_KEYS for p in permissions)


def test_one_account_whose_facts_carry_different_stand_ins_gets_an_entry_for_each_stand_in_and_is_never_named():
    first, second = _fact_for("a global order-to-cash software provider", named=False), _fact_for("a global finance software provider", named=False)
    owners = {first.id: OTHER, second.id: OTHER}
    labels = {OTHER: "a customer"}  # the account's own label is generic because its facts do not agree on one stand-in
    got = shapes.client_permissions([_permission("quote", account=OTHER)], labels.__getitem__, lambda _: True, [first, second], lambda f: owners[f.id])
    assert sorted(e["client"] for e in got) == ["a customer", "a global finance software provider", "a global order-to-cash software provider"]
    assert all(e["numbers_ok"] is True and e["name_ok"] is False and e["quote_ok"] is True for e in got)  # the account's quote permission covers its stand-in entries too


def test_a_named_fact_without_a_permission_row_is_unchanged_and_a_requested_row_adds_nothing():
    fact = _fact()
    [entry] = shapes.client_permissions([_permission("case_study", status="requested")], label, lambda _: False, [fact], lambda _: ACCOUNT)
    assert entry == {"client": "Encore Co", "name_ok": False, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ""}
