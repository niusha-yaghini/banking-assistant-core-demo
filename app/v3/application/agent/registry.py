"""Approved, typed, read-only capability catalog. No dynamic code or effects."""
from collections.abc import Mapping
from pydantic import Field
from ..contracts import Contract, ValueReference
from app.v3.domain.banking.contracts import AccountID, LoanID, RESULT_MODELS
from ..banking.fixtures import MockBankingReader
from app.v3.domain.banking.access import PERMISSION
from .capabilities import Capability, EmptyArguments, CapabilityMetadata

class TransactionArguments(Contract):
    account_id: AccountID | ValueReference | None = Field(default=None, description="Authorized account_id from list_accounts, or an observation_id and field path. Omit for all accounts.")

class InstallmentArguments(Contract):
    loan_id: LoanID | ValueReference | None = Field(default=None, description="Authorized loan_id from list_loans, or an observation_id and field path. Omit for all loans.")

def _linked_native_schema(schema):
    # Model-facing only. Strict native ID patterns, reference depth and scope
    # remain enforced by the registered argument model and executor.
    name=next(iter(schema['properties']))
    s={'type':'string'}
    return {'type':'object','additionalProperties':False,'properties':{name:{
        'anyOf':[s,{'type':'object','required':['observation_id'],'additionalProperties':False,
        'properties':{'observation_id':s,'path':{'type':'array','items':{'anyOf':[s,{'type':'integer'}]}}}}, {'type':'null'}],
        'description':'Observed ID or observation_id/path; omit for all.'}}}

class CapabilityRegistry(Mapping):
    def __init__(self, capabilities):
        self._items = {}
        for cap in capabilities:
            if (cap.name in self._items or cap.effect != 'READ_ONLY' or cap.version < 1
                    or not 0 <= cap.reuse_seconds <= 300 or not cap.permissions
                    or not callable(cap.execute) or type(cap.eager_schema) is not bool
                    or (cap.fingerprint_adapter is not None and not callable(cap.fingerprint_adapter)) or cap.node_type not in ('DATA_QUERY','COMPUTATION','WORKFLOW')
                    or (cap.reference_adapter is None)!=(cap.resolved_arguments is None)
                    or (cap.resolved_arguments is not None and (not callable(cap.reference_adapter) or not isinstance(cap.resolved_arguments,type) or not issubclass(cap.resolved_arguments,Contract)))
                    or not isinstance(cap.result_schema, type)
                    or not issubclass(cap.result_schema, Contract)):
                raise ValueError('Invalid or duplicate capability')
            self._items[cap.name] = cap
    def __getitem__(self,key): return self._items[key]
    def __iter__(self): return iter(self._items)
    def __len__(self): return len(self._items)


def banking_registry(reader=None, *, service=None, settings=None, computation=None):
    if reader is None and getattr(settings,'banking_provider',None)=='omidbank':
        from app.v3.application.ports.storage import StorageUnavailable
        raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
    if reader is None: reader = MockBankingReader()
    from ..data_access.service import SemanticBankingService
    from ..data_access.tools import semantic_capabilities
    from ..computation.tools import computation_capabilities
    service = service or SemanticBankingService(reader, settings=settings)
    def handler(entity):
        async def read(context,args):
            return await reader.read(context,entity,**args.model_dump(exclude_none=True))
        return read
    definitions = [('get_customer_profile','Read synthetic customer profile','customer',EmptyArguments),
        ('list_accounts','Read synthetic accounts and balances in rial and toman','accounts',EmptyArguments),
        ('list_cards','Read masked synthetic cards and linked account IDs','cards',EmptyArguments),
        ('list_transactions','Read limited synthetic transaction sample; optional account_id from list_accounts','transactions',TransactionArguments),
        ('list_loans','Read synthetic loans and outstanding debts','loans',EmptyArguments),
        ('list_installments','Read synthetic installments; optional loan_id from list_loans','installments',InstallmentArguments)]
    async def available(context,args):
        return {'banking_available':PERMISSION.issubset(context.permissions),'mode':'MOCK','read_only':True,'financial_execution':False}
    from ..workflows.analytical import capabilities as analytical_capabilities
    from ..workflows.read_extensions import capabilities as extended_read_capabilities
    extended=[]
    if getattr(settings,'workflow_first_enabled',False):
        extended=analytical_capabilities(reader,settings)+extended_read_capabilities(reader)
    return CapabilityRegistry([Capability('available_capabilities','Read current supported synthetic capabilities',EmptyArguments,available,result_schema=CapabilityMetadata,eager_schema=True),
        *(Capability(name,description,model,handler(entity),permissions=PERMISSION, source=('omidbank-simulator-v1' if getattr(settings,'banking_provider',None)=='omidbank' else 'mock-banking-v1'), result_schema=RESULT_MODELS[entity],
                     reuse_seconds=30, trace_arguments=True,eager_schema=name=='list_accounts',model_schema_adapter=_linked_native_schema if model in (TransactionArguments,InstallmentArguments) else None) for name,description,entity,model in definitions),
        *semantic_capabilities(service), *computation_capabilities(service,computation),
        *extended])
