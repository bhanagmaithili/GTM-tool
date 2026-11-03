"""The main mailbox's sync hands mail about a send-as alias to the alias (spec 49.5), with the headers it's matched on."""
from app.clients import gmail_inbox
from app.clients.gmail_inbox import EmailMessage
from app.services import mailbox_capture


async def test_alias_mail_carries_delivered_to_thread_and_labels_and_says_when_it_was_the_alias_s(monkeypatch):
    seen = {}

    async def from_main_mailbox(session, user_id, message, now):
        seen.update(user=user_id, message=message)
        return True

    from gtm.modules.outreach import alias_sync

    monkeypatch.setattr(alias_sync, "from_main_mailbox", from_main_mailbox)
    msg = EmailMessage(
        message_id="<r1@x>", gmail_id="g1", subject="Re: Hello", from_addr="dana@acme.example", to_addrs=["ada@beacon.li"], thread_id="t1", labels=["INBOX"],
        body_text="Tell me more", headers={"delivered-to": "ada@beaconli.com", "from": "Dana <dana@acme.example>"},
    )
    assert await mailbox_capture.alias_mail(None, msg, "user-1") is True
    message = seen["message"]
    assert seen["user"] == "user-1" and message.id == "g1" and message.thread_id == "t1" and message.labels == ["INBOX"]
    assert message.header("delivered-to") == "ada@beaconli.com" and message.header("subject") == "Re: Hello" and message.text == "Tell me more"


def test_a_parsed_message_keeps_every_header():
    client = gmail_inbox.GmailInboxClient.__new__(gmail_inbox.GmailInboxClient)
    raw = {"threadId": "t1", "labelIds": ["INBOX"], "payload": {"mimeType": "text/plain", "headers": [{"name": "Delivered-To", "value": "ada@beaconli.com"}, {"name": "From", "value": "dana@acme.example"}], "body": {}}}
    parsed = client._parse_message(raw, "g1")
    assert parsed.headers["delivered-to"] == "ada@beaconli.com" and parsed.thread_id == "t1"
