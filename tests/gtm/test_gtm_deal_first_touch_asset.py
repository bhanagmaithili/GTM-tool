"""Ask 30: the asset a deal's first marketing touch came through (deals.marketing_attribution.asset) shows on the deal record, with its title when the register has it."""
from __future__ import annotations

import uuid

from gtm.modules.marketing_assets.models import AssetRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


async def test_the_deal_record_names_the_first_touch_asset(api, db_session):
    ae = await make_user(db_session, role="ae")
    h = bearer(token_for(ae, "ae"))
    account = await make_account(db_session, name="Acme")
    asset = AssetRecord(id=uuid.uuid4(), title="Big Book of onboarding", kind="pdf", asset_key="big-book-q4", created_by_id=ae)
    db_session.add(asset)
    await db_session.flush()
    by_key = await make_deal(db_session, account, name="By key", marketing_attribution={"asset": "Big-Book-Q4", "campaign": "q4"})
    by_id = await make_deal(db_session, account, name="By id", marketing_attribution={"asset_id": str(asset.id)})
    unknown = await make_deal(db_session, account, name="Unknown key", marketing_attribution={"asset": "old-webinar"})
    none = await make_deal(db_session, account, name="No touch")
    await db_session.commit()

    got = {name: (await api.get(f"/api/v2/deals/{deal}", headers=h)).json() for name, deal in (("key", by_key), ("id", by_id), ("unknown", unknown), ("none", none))}
    assert (got["key"]["first_touch_asset"], got["key"]["first_touch_asset_title"]) == ("Big-Book-Q4", "Big Book of onboarding")
    assert (got["id"]["first_touch_asset"], got["id"]["first_touch_asset_title"]) == ("big-book-q4", "Big Book of onboarding")
    assert (got["unknown"]["first_touch_asset"], got["unknown"]["first_touch_asset_title"]) == ("old-webinar", None)
    assert (got["none"]["first_touch_asset"], got["none"]["first_touch_asset_title"]) == (None, None)
