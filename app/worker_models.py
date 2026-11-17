"""Load every table/model module of the new stack, and nothing else, so a Celery worker's metadata is complete (a foreign key like mp_metric_value.motion_id -> mp_motion resolves).

A worker only imports what its tasks name, so a task writing across modules failed with NoReferencedTableError (the first live Brevo run, 17 Nov) while every test passed: the test process imports the whole app.
Importing ``gtm.app`` fixes that but pulls the routers and services with it, including the document libraries (openpyxl, docx, pptx) that a worker must not carry
(tests/test_zippy_document_storage.py guards that). So this imports only the modules that define tables: ``models``, ``*_models``, ``tables``, plus the platform's identity and base.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil

logger = logging.getLogger(__name__)
PLATFORM = ("gtm.platform.db", "gtm.platform.identity")


def _is_model_module(name: str) -> bool:
    last = name.rsplit(".", 1)[-1]
    return last in ("models", "tables") or last.endswith("_models")


def load_all_models() -> list[str]:
    """Import every model module under gtm.modules (and the platform's). Returns the ones that failed to import (logged, never raised: the tasks that need them fail one by one, as before)."""
    failed: list[str] = []
    import gtm.modules as modules

    names = [*PLATFORM]
    for info in pkgutil.walk_packages(modules.__path__, "gtm.modules."):
        if _is_model_module(info.name):
            names.append(info.name)
    for name in names:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001
            failed.append(name)
            logger.exception("worker_models: could not import %s", name)
    return failed
