"""Beacon GTM CRM, rebuilt module by module (docs/rewrite/PLAN.md).

Rules that keep the rewrite clean while it runs inside the legacy app:

* ``gtm`` never imports the legacy ``app`` package. Legacy code may call
  ``gtm`` services ("branch by abstraction"), never the other way round.
* ``gtm.platform`` holds cross-cutting plumbing and imports no module.
* Each module under ``gtm.modules`` owns its tables; other modules reach it
  through its ``service`` functions.

``tests/gtm/test_architecture.py`` and the import-linter contracts in
``pyproject.toml`` enforce these rules in CI.
"""
