"""LinkedIn lead sheet automation: row cleaning, validation, email, endpoint auth."""
from app.services.linkedin_leads import build_lead_email, clean_row, note_text, validate_row


def test_clean_row_accepts_sheet_headers():
    row = clean_row({"First Name": " Ann ", "Last Name": "Lee", "Email": "ANN@X.com ", "Company": "Acme", "AI Summary": "hot", "Date": "2026-10-29"})
    assert row == {"first_name": "Ann", "last_name": "Lee", "email": "ann@x.com", "company": "Acme", "ai_summary": "hot", "date": "2026-10-29"}


def test_validate_row_reports_what_is_missing():
    base = clean_row({"First Name": "Ann", "Last Name": "Lee", "Email": "a@x.com", "Company": "Acme"})
    assert validate_row(base) is None
    assert "company" in validate_row({**base, "company": ""})
    assert "first name" in validate_row({**base, "first_name": ""})
    assert "last name" in validate_row({**base, "last_name": ""})
    assert "invalid" in validate_row({**base, "email": "not-an-email"})


def test_note_and_email_carry_the_summary():
    row = clean_row({"First Name": "Ann", "Email": "a@x.com", "Company": "Acme", "AI Summary": "Wants a demo", "Date": "2026-10-29"})
    assert "Wants a demo" in note_text(row) and "2026-10-29" in note_text(row)
    subject, plain, html_body = build_lead_email(
        {"name": "Ann Lee", "company": "Acme", "email": "a@x.com", "ai_summary": "Wants <b>a demo", "date": "2026-10-29", "contact_id": "abc"}
    )
    assert subject == "New LinkedIn MQL: Ann Lee (Acme)"
    assert "Wants a demo" not in html_body and "&lt;b&gt;" in html_body  # escaped
    assert "/prospects/abc" in plain


def test_endpoint_refuses_without_the_secret(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_LEADS_SECRET", "")
    assert client.post("/api/v1/linkedin-leads", json={}).status_code == 401
    monkeypatch.setattr(settings, "LINKEDIN_LEADS_SECRET", "s3cret")
    assert client.post("/api/v1/linkedin-leads", json={}, headers={"X-Beacon-Webhook-Secret": "wrong"}).status_code == 401
