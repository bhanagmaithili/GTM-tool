"""The Approvals tab on Marketing's Events item shows to the same capabilities the server lets read the page (guard vs visibility)."""
import re
from pathlib import Path

from gtm.modules.events import finance


def test_the_approvals_tab_capabilities_are_the_servers_readers():
    roles = (Path(__file__).resolve().parents[2] / "frontend/src/shared/session/roles.ts").read_text()
    shown = tuple(re.findall(r'"([a-z_]+)"', re.search(r"APPROVALS_CAPABILITIES = \[(.*?)\]", roles).group(1)))
    assert shown == finance.READ_CAPABILITIES
