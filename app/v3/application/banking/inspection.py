"""Read a single authorized, masked bank snapshot for the inspector."""
import re

from app.v3.application.ports.banking import BankingReader
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.domain.banking.access import authorize
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.domain.security.context import SecurityContext


async def inspect_snapshot(bank: BankingReader, context: SecurityContext):
    """Return the legacy snapshot plus a masked directory from the same scoped read.

    The persisted bank contract stays unchanged. Registered destinations live in
    workflow metadata, not the six base entities. Do not expose opaque tokens or
    full numbers in the development inspector, and never call the model.
    """
    authorize(context)
    read_with_metadata = getattr(bank, 'snapshot_with_metadata', None)
    if callable(read_with_metadata):
        snapshot, metadata = await read_with_metadata(context)
    else:
        snapshot, metadata = await bank.snapshot(context), {}
    authorize(context)
    day, rows = semantic_view(snapshot, context.customer_id, metadata=metadata)
    names = {r['recipient_id']: r['alias'] for r in rows['recipients']}
    items = []
    for destination in rows['destinations']:
        masked = destination['masked_reference']
        if not re.fullmatch(r'SYN-\*{4}-[0-9]{2}', masked):
            raise StorageUnavailable('MOCK_BANK_SNAPSHOT_INVALID')
        items.append({'recipient': names[destination['recipient_id']],
                      'alias': destination['alias'], 'kind': destination['kind'],
                      'masked_reference': masked})
    return {'source': snapshot['customer']['source'], 'synthetic': True, 'entities': {k:v for k,v in snapshot.items() if k not in metadata.get('unavailable',[])}, 'unavailable_entities':sorted(set(metadata.get('unavailable',[]))), 'loan_summaries':metadata.get('loan_summaries',[]),
            'saved_destinations': {'as_of': day.isoformat(), 'count': len(items), 'items': items,
                                   **({'availability': 'UNAVAILABLE'} if metadata.get('remote') else {})}}
