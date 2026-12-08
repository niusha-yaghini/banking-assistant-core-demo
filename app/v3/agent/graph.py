"""Incremental validated DAG and deterministic projection from durable events.

The event store is the physical storage for graph nodes/edges and immutable
observations. Nothing here requests an inference or fabricates a planned step.
"""
import asyncio
from copy import deepcopy
from typing import Literal
from pydantic import Field
from ..contracts import Contract, Identifier, JsonObject

NodeType = Literal['USER_INTERACTION','INFERENCE','DATA_QUERY','COMPUTATION','OBSERVATION','RESPONSE','WORKFLOW']
NodeStatus = Literal['PENDING','RUNNING','SUCCESS','FAILED','REUSED','CANCELLED']

class GraphIntegrityError(ValueError):
    pass

class GraphNode(Contract):
    node_id: Identifier
    node_type: NodeType
    name: Identifier
    parents: tuple[Identifier,...] = ()
    data_parents: tuple[Identifier,...] = ()
    status: NodeStatus
    details: JsonObject = Field(default_factory=dict)


class Graph:
    def __init__(self):
        self.nodes = {}

    def propose(self,payload):
        key=payload['node_id']
        previous=self.nodes.get(key)
        details={k:deepcopy(v) for k,v in payload.items() if k not in ('node_id','node_type','parents','data_parents','name','status','event_fingerprint','client_event_id')}
        if previous is None:
            candidate=GraphNode(node_id=key,node_type=payload['node_type'],name=payload['name'],
                parents=payload.get('parents',()),data_parents=payload.get('data_parents',()),
                status=payload['status'],details=details)
            if key=='request':
                if self.nodes or candidate.parents or candidate.node_type!='USER_INTERACTION' or candidate.status!='SUCCESS':
                    raise GraphIntegrityError('Invalid root')
            elif (not candidate.parents or len(candidate.parents)!=len(set(candidate.parents)) or key in candidate.parents
                    or any(p not in self.nodes or self.nodes[p].status not in ('SUCCESS','REUSED') for p in candidate.parents)
                    or not set(candidate.data_parents).issubset(candidate.parents)):
                raise GraphIntegrityError('Unresolved or cyclic dependency')
            return candidate
        if any(k in payload and payload[k]!=previous.model_dump(mode='json')[k] for k in ('node_type','name','parents','data_parents')):
            raise GraphIntegrityError('Immutable graph identity')
        status=payload['status']
        if previous.status!='RUNNING' or status not in ('SUCCESS','FAILED','CANCELLED'):
            raise GraphIntegrityError('Invalid graph transition')
        return GraphNode.model_validate({**previous.model_dump(),'status':status,'details':{**previous.details,**details}})

    def commit(self,candidate):
        self.nodes[candidate.node_id]=candidate

    def finish(self,kind):
        # Terminal run events are the authority, not a response validated in memory.
        for key,node in list(self.nodes.items()):
            if node.status in ('PENDING','RUNNING'):
                if kind=='RUN_COMPLETED' and node.node_type=='RESPONSE' and node.status=='PENDING':
                    status='SUCCESS'
                else:
                    status='CANCELLED' if kind=='RUN_CANCELLED' or node.node_type!='RESPONSE' else 'FAILED'
                self.nodes[key]=node.model_copy(update={'status':status})

    def snapshot(self):
        return {'available':bool(self.nodes),'nodes':[n.model_dump(mode='json') for n in self.nodes.values()],
            'edges':[{'from':p,'to':n.node_id,'kind':'DATA' if p in n.data_parents else 'CONTROL'}
                    for n in self.nodes.values() for p in n.parents]}

class ExecutionTrace:
    def __init__(self,record):
        self.record=record
        self.graph=Graph()
        self._lock=asyncio.Lock()

    async def emit(self,kind,payload):
        async with self._lock:
            node=self.graph.propose(payload)
            await self.record(kind,payload)
            self.graph.commit(node)


def project_graph(events):
    graph=Graph()
    for event in events:
        payload=event.payload
        if 'node_id' in payload:
            graph.commit(graph.propose(payload))
        if event.type in ('RUN_COMPLETED','RUN_FAILED','RUN_CANCELLED'):
            graph.finish(event.type)
    return graph.snapshot()
