"""Scoped, bounded query executor over the approved banking read port.

No SQL, arbitrary code, dynamic identity, or financial writes. The current
adapter loads a bounded authorized snapshot; a future adapter can push down the
same validated query plan to its own data source.
"""
import base64
import hashlib
import hmac
import json
import operator
import secrets
from datetime import date
from ..banking.fixtures import authorize
from ..banking.ports import BankingReader
from ..contracts import ValueReference
from ..storage.ports import StorageUnavailable
from ..security.context import AccessDenied, SecurityContext
from .catalog import CATALOG, CATALOG_VERSION, describe, field_spec, installment_status_field, INSTALLMENT_STATUS_GROUPS
from .contracts import QueryArguments, DescribeArguments, DescribeResult, QueryResult, Predicate, predicates, PERIOD_FIELDS
from .fixture_view import semantic_view, subtract_months


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()


def _matches(row,node,entity=None,includes=()):
    if node is None: return True
    if not isinstance(node,Predicate):
        values=(_matches(row,child,entity,includes) for child in node.children)
        return all(values) if node.op=='AND' else any(values)
    actual=row[node.field]; value=node.value
    if node.op=='IS_NULL': return actual is None
    if actual is None: return False
    if entity and node.op in ('EQ','NE','IN') and installment_status_field(entity,node.field,includes):
        operands=value if node.op=='IN' else [value]
        members={member for operand in operands for member in INSTALLMENT_STATUS_GROUPS.get(operand,(operand,))}
        return actual not in members if node.op=='NE' else actual in members
    if node.op=='IN': return actual in value
    if node.op in ('BETWEEN','IN_PERIOD'): return value[0]<=actual<=value[1]
    return {'EQ':operator.eq,'NE':operator.ne,'GT':operator.gt,'GTE':operator.ge,'LT':operator.lt,'LTE':operator.le}[node.op](actual,value)


class SemanticBankingService:
    def __init__(self,reader: BankingReader, *, settings=None):
        self.reader=reader
        self.window_months=getattr(settings,'transaction_window_months',3)
        self.default_limit=getattr(settings,'query_default_page_size',20)
        self.max_limit=getattr(settings,'query_max_page_size',100)
        self.inline_limit=getattr(settings,'query_inline_rows',10)
        # Opaque continuation token scoped to this process, session, customer,
        # conversation, catalog, snapshot and normalized query. Restart expires
        # cursors; no signing secret is persisted or provided to the model.
        self._cursor_key=secrets.token_bytes(32)

    async def catalog(self,context: SecurityContext,args: DescribeArguments):
        authorize(context)
        return DescribeResult.model_validate(describe(args.entity)).model_dump(mode='json',exclude_none=True)

    def _signature(self,fingerprint,offset):
        digest=hmac.new(self._cursor_key,canonical([fingerprint,offset]),hashlib.sha256).digest()[:16]
        return base64.urlsafe_b64encode(digest).decode().rstrip('=')

    def _cursor(self,fingerprint,offset):
        return f'{offset}.{self._signature(fingerprint,offset)}'

    def _offset(self,token,fingerprint):
        if token is None: return 0
        try:
            raw,signature=token.split('.',1)
            offset=int(raw)
            if raw!=str(offset) or not 1<=offset<=1000 or not hmac.compare_digest(signature,self._signature(fingerprint,offset)):
                raise ValueError()
            return offset
        except (ValueError,AttributeError,TypeError,UnicodeError):
            # Same generic denial for changed query, wrong chat, stale/tampered cursor.
            raise AccessDenied('ACCESS_DENIED') from None

    async def _prepare(self,context: SecurityContext,args: QueryArguments):
        authorize(context)
        # Revalidate at the service boundary even for calls outside the agent.
        args=QueryArguments.model_validate(args.model_dump(mode='json',by_alias=True,exclude_none=True))
        preds=predicates(args.filter)
        if isinstance(args.cursor,ValueReference) or any(isinstance(v,ValueReference) for p in preds for v in (p.value if isinstance(p.value,list) else [p.value])):
            raise ValueError('Unresolved reference')
        limit=args.limit or self.default_limit
        if limit>self.max_limit: raise ValueError('Page size exceeds policy')
        spec=CATALOG[args.entity]
        fields=list(args.fields or spec.fields)
        snapshot_with_metadata=getattr(self.reader,'snapshot_with_metadata',None)
        if callable(snapshot_with_metadata):
            snapshot,metadata=await snapshot_with_metadata(context)
        else:
            snapshot,metadata=await self.reader.snapshot(context),{}
        authorize(context)
        if metadata.get('remote') and (args.entity in metadata['unavailable'] or args.entity in ('recipients','destinations','banking_policies') or any(r in metadata['unavailable'] for r in args.include)):
            raise StorageUnavailable('OMIDBANK_ENTITY_UNAVAILABLE')
        day,rows=semantic_view(snapshot,context.customer_id,metadata=metadata)
        if metadata.get('remote') and args.entity=='payment_records' and (
                'installments' in metadata['unavailable'] or
                len(rows['payment_records'])!=sum(i['status']=='PAID' for i in rows['installments'])):
            raise StorageUnavailable('OMIDBANK_ENTITY_UNAVAILABLE')
        # Validate all identifier operands independently, even under OR/NE or
        # branches that would otherwise short-circuit. No existence oracle.
        for p in preds:
            field=field_spec(args.entity,p.field,args.include)
            if field.kind=='id' and p.op!='IS_NULL':
                target=CATALOG[field.target]
                allowed={r[target.key] for r in rows[field.target]}
                values=p.value if isinstance(p.value,list) else [p.value]
                if any(v not in allowed for v in values): raise AccessDenied('ACCESS_DENIED')
        source=rows[args.entity]
        coverage={'complete':True,'reason':'SNAPSHOT','note':'Complete for the authorized synthetic snapshot.'}
        if args.entity=='installments' and any(r.get('due_date') is None for r in source):
            coverage['undated_count']=sum(r.get('due_date') is None for r in source)
        if args.entity=='transactions':
            start=subtract_months(day,self.window_months)
            from ..calendar import resolve_period
            requested=resolve_period(args.period,day) if args.period else (start,day)
            lower,upper=max(start,requested[0]),min(day,requested[1])
            def period(a,b): return {'from':a.isoformat(),'to':b.isoformat()}
            reason=('OUTSIDE_ACCESS_WINDOW' if lower>upper else 'PARTIAL_ACCESS_WINDOW' if (lower,upper)!=requested else 'LIMITED_SYNTHETIC_SAMPLE')
            coverage={'complete':False,'reason':reason,'note':'Limited synthetic sample; not a full statement.',
                      'requested':period(*requested),'accessible':period(start,day)}
            if lower<=upper:
                coverage['effective']=period(lower,upper)
                source=[r for r in source if lower.isoformat()<=r['date']<=upper.isoformat()]
            else: source=[]
        elif args.period is not None:
            from ..calendar import resolve_period
            lower,upper=resolve_period(args.period,day,full_current=args.entity=='installments')
            field=PERIOD_FIELDS[args.entity]
            coverage['requested']={'from':lower.isoformat(),'to':upper.isoformat()}
            coverage['effective']=dict(coverage['requested'])
            if coverage.get('undated_count'):
                coverage.update(complete=False,reason='UNKNOWN_DATES',note='Undated installments excluded from temporal results.')
            source=[r for r in source if r.get(field) is not None and lower.isoformat()<=r[field]<=upper.isoformat()]
        joined=[]
        scoped_count=0
        # Only standalone conjunctive account restrictions define the scope.
        def scope_predicates(node):
            if isinstance(node,Predicate):
                return [node] if node.field in ('account_id','account.account_id','account.alias') else []
            if node is not None and node.op=='AND':
                return [p for child in node.children for p in scope_predicates(child)]
            return []
        scope_filters=scope_predicates(args.filter) if args.entity=='transactions' else []
        indexes={n:{r[spec.relations[n].remote_key]:r for r in rows[spec.relations[n].target]} for n in args.include}
        for row in source:
            expanded=dict(row)
            for name in args.include:
                rel=spec.relations[name]
                target=indexes[name][row[rel.local_key]]
                expanded.update({name+'.'+k:v for k,v in target.items()})
            if all(_matches(expanded,p) for p in scope_filters): scoped_count+=1
            if _matches(expanded,args.filter,args.entity,args.include): joined.append(expanded)
        # Stable deterministic tie order before projection/paging. For date-led
        # transaction history keep the persisted ledger order within a day:
        # new mock debits/credits are prepended by the financial workflow.
        # Other sorts retain the existing opaque identity tie breaker.
        order=[(s.field,s.direction) for s in args.sort] or list(spec.default_sort)
        if spec.key and not (args.entity=='transactions' and order and order[0][0]=='date'):
            joined.sort(key=lambda r:r[spec.key])
        for field,direction in reversed(order):
            joined.sort(key=lambda r:(r[field] is not None, r[field]),reverse=direction=='DESC')
            if field.split('.')[-1]=='due_date': joined.sort(key=lambda r:r[field] is None)
        authorize(context)
        return args,day,joined,fields,order,coverage,{"snapshot":snapshot,"metadata":metadata},limit,scoped_count

    async def analysis_rows(self,context: SecurityContext,args: QueryArguments):
        """Full bounded matched set before projection and pagination. Never use a page as the whole set."""
        if args.limit is not None or args.cursor is not None:
            raise ValueError('Analysis cannot use a page limit or cursor')
        args,day,joined,fields,order,coverage,_,_,_=await self._prepare(context,args)
        return args,day,joined,fields,order,coverage

    async def query_for_agent(self,context: SecurityContext,args: QueryArguments):
        return await self.query(context,args,retain_identity=True)

    async def query(self,context: SecurityContext,args: QueryArguments, *, retain_identity=False):
        args,day,joined,fields,order,coverage,snapshot,limit,source_count=await self._prepare(context,args)
        identity=args.model_dump(mode='json',by_alias=True,exclude_none=True,exclude={'cursor','limit','fields','sort'})
        identity.update(fields=fields,limit=limit,sort=order)
        fingerprint=hashlib.sha256(canonical({'scope':context.scope.model_dump(), 'session':context.session_id,
            'catalog':CATALOG_VERSION,'query':identity,'window':self.window_months,
            'snapshot':hashlib.sha256(canonical(snapshot)).hexdigest()})).hexdigest()
        offset=self._offset(args.cursor,fingerprint)
        if offset and offset>=len(joined): raise AccessDenied('ACCESS_DENIED')
        items=[{f:r[f] for f in fields} for r in joined[offset:offset+limit]]
        more=offset+len(items)<len(joined)
        result={'status':'SUCCESS' if items else 'EMPTY','entity':args.entity,'as_of':day.isoformat(),
                'fields':fields,'items':items,'count':len(items),'coverage':coverage,
                'page':{'limit':limit,'offset':offset,'total_matches':len(joined),'has_more':more,
                        'next_cursor':self._cursor(fingerprint,offset+len(items)) if more else None}}
        if not items:
            result['empty_reason']=('OUTSIDE_ACCESS_WINDOW' if coverage['reason']=='OUTSIDE_ACCESS_WINDOW'
                else 'NO_ROWS_IN_SCOPE' if not source_count else 'FILTER_NO_MATCH')
        if retain_identity and CATALOG[args.entity].key is not None:
            result['row_identity_refs']=[r[CATALOG[args.entity].key] for r in joined[offset:offset+limit]]
        authorize(context)
        return QueryResult.model_validate(result).model_dump(mode='json',by_alias=True,exclude_none=True)
