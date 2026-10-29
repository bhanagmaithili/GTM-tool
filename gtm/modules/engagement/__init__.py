"""Engagement: how a deal, an account or a prospect is being worked by us, and how the client is responding.

One model for every screen (the board, the deal, the account, the prospect), so they never disagree:
- ``rules`` turns each activity and meeting into rep or client engagement, or nothing (who did what);
- ``summary`` turns those events into a state ("Waiting on us", "Engaged", "Cooling", "Chasing", "Gone quiet"),
  its reason, the last touch on each side, the response rate, the people engaged and a weekly trend;
- ``store`` reads the events for one record or for the whole board (cached per deal until its touches change);
- ``service`` turns them into what the API sends: a card's brief, a record's full picture;
- ``settings`` keeps the workspace's thresholds (Settings → Pipeline).
"""
