"""Research the team can check: what the AI found about an account or a person, and the call and meeting prep built on it.

Every brief is written from sources it can point to: web pages Claude searched and read (our own tools through
treg when TREG_TOKEN is set, else Anthropic's web search and fetch tools), our own CRM records (emails, calls,
meetings, notes) and Beacon's knowledge (what admins say about Beacon, the team's knowledge library). A claim cites
the sources it rests on; a cited source the run never saw is dropped, so nothing points at a page nobody read.

- ``sources`` keeps every source a run saw and resolves what a brief cites;
- ``agent`` runs Claude with web search and fetch until it hands in a brief through a tool;
- ``web`` is those search and fetch tools when they're ours: capped per run, paid per call through treg;
- ``beacon`` is what we know about Beacon itself: the admins' description, the team's playbook and library;
- ``runs`` stores each brief (``research_briefs``): one row per run, the latest ready one is read;
- ``account`` (and the call and meeting preps) say what to research and how to write it up.
"""
