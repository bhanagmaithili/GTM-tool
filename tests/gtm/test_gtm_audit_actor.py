"""Record history names the person behind classic-app edits, not just v2 ones."""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database import bind_audit_actor
from tests.gtm.factories import make_account, make_user


async def test_classic_requests_name_the_editor_in_every_transaction(gtm_database_url):
    # Real commits (not the rolled-back test transaction), so the per-transaction
    # binding is exercised; the rows are removed at the end.
    engine = create_async_engine(gtm_database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as setup:
        user = await make_user(setup, role="sdr")
        account = await make_account(setup, name="Attributed")
        await setup.commit()
    try:
        async with sessions() as session:
            # get_current_user runs after the request's first query has opened a transaction.
            await session.execute(select(1))
            await bind_audit_actor(session, user)
            await session.execute(text("UPDATE companies SET industry = 'Payroll' WHERE id = :id"), {"id": account})
            await session.commit()
            # A later transaction in the same request is attributed too.
            await session.execute(text("UPDATE companies SET region = 'EMEA' WHERE id = :id"), {"id": account})
            await session.commit()

        async with sessions() as check:
            actors = (
                await check.scalars(
                    text("SELECT actor_id FROM audit_log WHERE row_id = :id AND action = 'update' ORDER BY id"),
                    {"id": account},
                )
            ).all()
        assert actors == [user, user]
    finally:
        async with sessions() as cleanup:
            batch = await cleanup.scalar(text("SELECT sourcing_batch_id FROM companies WHERE id = :id"), {"id": account})
            await cleanup.execute(text("DELETE FROM audit_log WHERE row_id = :id"), {"id": account})
            await cleanup.execute(text("DELETE FROM companies WHERE id = :id"), {"id": account})
            await cleanup.execute(text("DELETE FROM sourcing_batches WHERE id = :id"), {"id": batch})
            await cleanup.execute(text("DELETE FROM users WHERE id = :id"), {"id": user})
            await cleanup.commit()
        await engine.dispose()
