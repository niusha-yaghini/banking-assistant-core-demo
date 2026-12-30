"""Opt-in PostgreSQL-backed semantic adapter test, no production database."""
import pytest
from app.v3.application.banking.fixtures import PERMISSION
from app.v3.persistence.banking import PostgresBankingReader
from app.v3.domain.queries.contracts import QueryArguments
from app.v3.application.data_access.service import SemanticBankingService
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import NotFound
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from test_m02_postgres_integration import settings, principal, make_chat, run


def test_real_m05_query_legacy_snapshot_persistence_paging_and_isolation(settings):
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings)
        _,owner=await principal(repo);_,foreign=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION});foreign=foreign.model_copy(update={'permissions':foreign.permissions|PERMISSION})
        _,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner);_,outsider=await make_chat(repo,foreign)
        reader=PostgresBankingReader(repo);base=await reader.snapshot(ctx);service=SemanticBankingService(reader)
        args={'entity':'transactions','include':['account'],'fields':['date','account.alias','amount_toman'],'limit':5}
        first=await service.query(ctx,QueryArguments.model_validate(args))
        assert first['count']==5 and first['page']['has_more'] and not first['coverage']['complete']
        next_args=QueryArguments.model_validate({**args,'cursor':first['page']['next_cursor']})
        second=await service.query(ctx,next_args);assert second['page']['offset']==5
        with pytest.raises(AccessDenied):await service.query(other,next_args)
        with pytest.raises(AccessDenied):await service.query(outsider,next_args)
        reopened=PostgresBankingReader(PostgresRepository(settings));assert await reopened.snapshot(ctx)==base
        foreign_query=QueryArguments.model_validate({'entity':'transactions','filter':{'field':'account_id','op':'EQ','value':base['accounts']['items'][0]['account_id']}})
        with pytest.raises(AccessDenied):await SemanticBankingService(reopened).query(outsider,foreign_query)
        await repo.delete(ctx,0)
        with pytest.raises(NotFound):await service.query(ctx,QueryArguments(entity='accounts'))
    run(scenario())
