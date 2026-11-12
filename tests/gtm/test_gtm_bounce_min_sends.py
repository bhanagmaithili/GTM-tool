"""How many sends an inbox needs before its bounce rate can pause it is a setting (Rakesh, 12 Nov: "I want to increase it to 50"). It was a
fixed 20. The default is 50; a number an admin sets in Settings > Outreach wins; both pause rules and both screens use the same one."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.settings_change import OutreachSettingsChange
from gtm.modules.outreach.vocabulary import HEALTH_MIN_SENDS
from gtm.modules.sequences import engine, manage
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.errors import Forbidden
from tests.gtm.test_gtm_outreach import admin_actor, rep_actor


async def test_the_default_is_fifty_and_an_admins_number_wins(db_session):
    admin = await admin_actor(db_session)
    assert HEALTH_MIN_SENDS == 50 and outreach_settings(await engine.settings(db_session))["bounce_min_sends"] == 50
    view = await outreach_settings_module.view(db_session, admin)
    assert view.bounce_min_sends == 50 and (await manage.sending_view(db_session, admin)).bounce_min_sends == 50

    view = await outreach_settings_module.save(db_session, admin, OutreachSettingsChange(bounce_min_sends=80))
    assert view.bounce_min_sends == 80 and outreach_settings(await engine.settings(db_session))["bounce_min_sends"] == 80
    assert (await manage.sending_view(db_session, admin)).bounce_min_sends == 80  # Settings > Sequences says the same number


async def test_only_someone_who_manages_campaigns_changes_it_and_within_sensible_bounds(db_session):
    rep = await rep_actor(db_session, role="sdr")
    with pytest.raises(Forbidden):
        await outreach_settings_module.save(db_session, rep, OutreachSettingsChange(bounce_min_sends=80))
    for bad in (0, 9, 201):
        with pytest.raises(ValidationError):
            OutreachSettingsChange(bounce_min_sends=bad)
    assert OutreachSettingsChange(bounce_min_sends=10).bounce_min_sends == 10 and OutreachSettingsChange(bounce_min_sends=200).bounce_min_sends == 200
