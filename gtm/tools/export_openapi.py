"""Print the /api/v2 OpenAPI document the frontend client is generated from.

    python -m gtm.tools.export_openapi > frontend/src/shared/api/openapi.json
"""
from __future__ import annotations

import json
import sys

from gtm.app import create_app


def main() -> None:
    json.dump(create_app().openapi(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
