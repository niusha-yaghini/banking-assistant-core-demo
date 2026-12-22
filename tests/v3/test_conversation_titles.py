"""Scoped automatic titles and compatibility with previously saved chats."""
import pytest
from app.v3.application.conversations.titles import DEFAULT_TITLE, opening_title
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from test_m02_postgres_integration import make_chat, principal, run, settings


def test_single_line_persian_title():
    text = "  ماندهٔ حساب‌هایم\nرا  با\t بدهی‌هایم مقایسه کن  "
    assert opening_title(text) == "ماندهٔ حساب‌هایم را با بدهی‌هایم مقایسه کن"
    assert opening_title("ب" * 80) == "ب" * 60
    assert opening_title("۱۲۳۴۵۶") == DEFAULT_TITLE


@pytest.mark.parametrize("custom", [None, "عنوان انتخابی", DEFAULT_TITLE])
def test_first_message_title_survives_restart_and_respects_renames(settings, custom):
    async def scenario():
        await migrate(settings)
        repo = PostgresRepository(settings)
        _, owner = await principal(repo)
        _, other = await principal(repo)
        chat, ctx = await make_chat(repo, owner)
        if custom is not None:
            chat = await repo.rename(ctx, custom, 0)
        message = "تسهیلات من\n و مبلغ هر قسط"
        first = await repo.accept_message(ctx, "first", message, chat.state_version)
        assert first.run_id == (await repo.accept_message(ctx, "first", message, chat.state_version)).run_id
        expected = custom or "تسهیلات من و مبلغ هر قسط"
        reopened = PostgresRepository(settings)
        stored = await reopened.get(owner, chat.conversation_id)
        assert stored.title == expected
        assert stored.state_version == chat.state_version + 1
        assert (await repo.list(owner, 10))[0].title == expected
        assert await repo.list(other, 10) == []
        if custom is None:
            # Reproduce an older default label without inserting a rename event.
            async with repo.connection() as conn:
                row = await (await conn.execute(
                    "UPDATE niusha_v3.conversations SET title=%s WHERE customer_id=%s AND conversation_id=%s "
                    "AND title=%s RETURNING updated_at", (DEFAULT_TITLE, ctx.customer_id, ctx.conversation_id, expected)
                )).fetchone()
                assert row["updated_at"] == stored.updated_at
            assert (await repo.get(owner, chat.conversation_id)) == stored
            assert (await repo.list(owner, 10))[0] == stored
            await repo.rename(ctx, "یادداشت من", stored.state_version)
            assert (await repo.list(owner, 10))[0].title == "یادداشت من"
    run(scenario())
