"""Upload parsing: headcount ranges (B16) and Excel-encoded CSVs (B17)."""
import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import prospecting
from app.services import account_sourcing
from app.services.account_sourcing_tabular import decode_csv_bytes, parse_csv

PARSERS = [account_sourcing._parse_employee_count, prospecting._parse_employee_count]


@pytest.mark.parametrize("parse", PARSERS)
@pytest.mark.parametrize("raw, expected", [
    ("11-50", 11),            # used to become 1150
    ("2-10", 2),              # used to become 210
    ("1,001-5,000", 1001),    # used to become 10,015,000
    ("1,001", 1001),
    ("1.234", 1234),
    ("10,001+", 10001),
    ("51+ (Jul 17, 2025)", 51),
    ("201 - 500 employees", 201),
    ("5000", 5000),
    ("10k+", 10000),
    ("1.5K", 1500),
    ("", None),
    ("n/a", None),
])
def test_employee_count_takes_the_first_number(parse, raw, expected):
    assert parse(raw) == expected


def test_utf8_and_bom_csv_decode():
    assert decode_csv_bytes("name\nZürich AG\n".encode("utf-8-sig")) == "name\nZürich AG\n"


def test_excel_cp1252_csv_falls_back_instead_of_500():
    content = "Company Name,Domain\nCafé Müller – GmbH,cafe.de\n".encode("cp1252")
    rows = parse_csv(content)
    assert rows[0]["company name"] == "Café Müller – GmbH"


def test_undecodable_csv_is_a_clean_400():
    # 0x81 is undefined in cp1252 and invalid as UTF-8.
    with pytest.raises(HTTPException) as exc:
        decode_csv_bytes(b"name\n\x81\x81\n")
    assert exc.value.status_code == 400


def test_prospecting_csv_uses_the_same_decoding():
    rows = prospecting._parse_csv("name,domain\nCafé,cafe.de\n".encode("cp1252"))
    assert rows[0]["name"] == "Café"
