"""The team's connected mailboxes: how each is syncing, and the addresses whose email is never logged.

Since Zippy CC was retired (2026-10-27) a rep's connected Gmail is the only way their email
reaches the CRM, so who has connected matters: the sales head sees it for the whole team, and
anyone without a working mailbox is nudged. Connecting, syncing and the matching itself stay in
the legacy app (app/services/personal_email_sync.py and app/services/mailbox_capture.py); this
module only reads ``user_email_connections`` (never its token column) and keeps
``email_never_log`` (migration 165).
"""
