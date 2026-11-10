"""Beacon AI's read of the notes comes back in more than one shape; every shape that carries the items is read (8 Nov 2026)."""
from __future__ import annotations

import json

import pytest

from gtm.modules.deals.vocabulary import GATED_FIELDS
from gtm.modules.meddpicc import evidence

ITEM = {"supports": 2, "why": "A call on 2026-10-30 shows it.", "sources": ["Call, 2026-10-30"]}
ITEMS = {field: {**ITEM, "supports": index % 4} for index, field in enumerate(GATED_FIELDS)}


def expect(said):
    out = evidence._clean(said)
    assert set(out) == set(GATED_FIELDS)
    assert {field: item["supports"] for field, item in out.items()} == {field: index % 4 for index, field in enumerate(GATED_FIELDS)}
    assert all(item["why"] == ITEM["why"] for item in out.values())


def test_the_usual_answer_an_object_of_items():
    expect({"items": ITEMS})


def test_a_list_of_one_key_objects_is_merged():
    expect({"items": [{field: item} for field, item in ITEMS.items()]})
    expect([{field: item} for field, item in ITEMS.items()])


def test_a_list_of_one_key_objects_named_by_label_or_with_json_text_values():
    expect({"items": [{evidence.LABELS[field].upper(): json.dumps(item)} for field, item in ITEMS.items()]})


def test_items_nested_once_more_or_sent_as_json_text():
    expect({"items": {"items": ITEMS}})
    expect({"items": {"items": [{field: item} for field, item in ITEMS.items()]}})
    expect(json.dumps({"items": [{field: item} for field, item in ITEMS.items()]}))
    expect({"items": json.dumps(ITEMS)})
    expect({"items": [json.dumps({field: item}) for field, item in ITEMS.items()]})


def test_a_list_of_entries_that_name_their_item_and_one_object_holding_several_items_still_read():
    expect({"items": [{"field": field, **item} for field, item in ITEMS.items()]})
    fields = list(ITEMS)
    expect({"items": [{key: ITEMS[key] for key in fields[:3]}, {key: ITEMS[key] for key in fields[3:]}]})
    expect([{"items": {key: ITEMS[key] for key in fields[:4]}}, {key: ITEMS[key] for key in fields[4:]}])


@pytest.mark.parametrize("said", [[], {"items": []}, {"items": {}}, {}, None, "not json", [{"unknown": ITEM}], [1, "x", None], {"items": [[]]}])
def test_an_answer_with_no_items_reads_as_none_and_never_raises(said):
    assert evidence._clean(said) == {}


def test_an_item_with_nothing_usable_is_left_out_not_read_as_not_started():
    out = evidence._clean({"items": [{GATED_FIELDS[0]: "no object here"}, {GATED_FIELDS[1]: ITEM}]})
    assert set(out) == {GATED_FIELDS[1]}
