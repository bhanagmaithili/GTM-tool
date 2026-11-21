"""A Celery worker process only imports what its tasks name, but many tasks write across modules (mp_metric_value -> mp_motion, asset_metrics -> marketing_assets, users...).
The first live Brevo run failed with NoReferencedTableError for that reason (17 Nov) while every test passed, because the test process imports the whole app. app/celery_app.py now loads
every MODEL module (app/worker_models.py) once for every task module, without the routers and services that pull in the document libraries. These tests prove it the way a worker meets it: a FRESH interpreter per task module."""

from __future__ import annotations

import ast
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[2]
TASKS = sorted(
    p
    for p in (ROOT / "app" / "tasks").glob("*.py")
    if p.name not in ("__init__.py", "_runner.py")
    and ("celery_app.task" in p.read_text() or "@shared_task" in p.read_text())
)  # the modules that DEFINE tasks; helpers (_runner, report_runner) and the signal handlers celery_app itself imports (job_health_signals) are loaded through them
CHECK = (
    "import app.tasks.{module}\n"
    "from sqlalchemy.orm import configure_mappers\n"
    "from gtm.platform.db import Base\n"
    "configure_mappers()\n"
    "missing = [t for t in ('mp_motion', 'mp_metric_value', 'marketing_assets', 'asset_metrics', 'users') if t not in Base.metadata.tables]\n"
    "assert not missing, missing\n"
    "from gtm.modules.marketing_plan.metric_models import MetricValueRecord\n"
    "from gtm.modules.marketing_assets.metrics_models import AssetMetric\n"
    "for model in (MetricValueRecord, AssetMetric):\n"
    "    for fk in model.__table__.foreign_keys:\n"
    "        fk.column  # raises NoReferencedTableError when the target table is unknown\n"
    "print('ok')\n"
)


def _one(path: pathlib.Path) -> tuple[str, str | None]:
    done = subprocess.run(
        [sys.executable, "-c", CHECK.format(module=path.stem)], capture_output=True, text=True, timeout=600, cwd=ROOT
    )
    return path.stem, None if done.returncode == 0 and "ok" in done.stdout else done.stderr[-400:]


def test_every_task_module_imported_alone_still_knows_every_table():
    """ONE fresh interpreter per app/tasks module (a few at a time), importing only that module: the mappers configure and the metric store's foreign keys resolve."""
    assert len(TASKS) > 20, "the task modules were not found"
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_one, TASKS))
    assert [(name, why) for name, why in results if why] == []


def test_every_task_module_loads_through_the_celery_app_which_loads_every_model():
    """The fix lives in ONE place (app/celery_app.py calls load_all_models). A task module that did not import the Celery app would bypass it, so each module that defines a task must."""
    assert "load_all_models" in (ROOT / "app" / "celery_app.py").read_text()
    stray = []
    for path in TASKS:
        source = path.read_text()
        tree = ast.parse(source)
        imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
        }
        if "app.celery_app" not in imported:
            stray.append(path.name)
    assert stray == [], f"task modules that do not import app.celery_app: {stray}"


def test_the_worker_loads_models_but_not_the_document_libraries_or_the_web_app():
    """After importing the Celery app in a fresh interpreter: the tables are known, and neither the heavy document libraries nor the web app (routers, services) came with them.
    tests/test_zippy_document_storage.py guards the libraries for one task; this guards the shared setup for all of them."""
    code = (
        "import sys\n"
        "import app.celery_app\n"
        "from gtm.platform.db import Base\n"
        "assert {'mp_motion', 'mp_metric_value', 'marketing_assets', 'asset_metrics', 'users'} <= set(Base.metadata.tables)\n"
        "heavy = [m for m in ('docx', 'openpyxl', 'pptx', 'pandas', 'numpy', 'PIL') if m in sys.modules]\n"
        "assert not heavy, heavy\n"
        "assert 'gtm.app' not in sys.modules, 'the web app was loaded into the worker'\n"
        "print('ok')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600, cwd=ROOT)
    assert done.returncode == 0 and "ok" in done.stdout, done.stderr[-800:]
