ALTER TABLE niusha_v3.mock_bank_snapshots ADD COLUMN generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0);
ALTER TABLE niusha_v3.mock_bank_snapshots ADD COLUMN bank_revision bigint NOT NULL DEFAULT 0 CHECK (bank_revision >= 0);
ALTER TABLE niusha_v3.mock_bank_snapshots ADD COLUMN workflow_data jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(workflow_data) = 'object');
CREATE TABLE niusha_v3.financial_operations (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    operation_id text NOT NULL,
    revision bigint NOT NULL CHECK (revision >= 0),
    status text NOT NULL CHECK (status IN ('WAITING_INPUT','AWAITING_CONFIRMATION','SUCCEEDED','FAILED','CANCELLED','EXPIRED','INVALIDATED')),
    generation bigint NOT NULL CHECK (generation > 0),
    bank_revision bigint NOT NULL CHECK (bank_revision >= 0),
    state_version bigint NOT NULL CHECK (state_version >= 0),
    plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object'),
    quote jsonb NOT NULL CHECK (jsonb_typeof(quote) = 'object'),
    digest char(64) NOT NULL,
    challenge char(32),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    receipt jsonb,
    error_code text,
    PRIMARY KEY(customer_id,conversation_id,operation_id),
    FOREIGN KEY(customer_id,conversation_id) REFERENCES niusha_v3.conversations,
    CHECK ((status = 'AWAITING_CONFIRMATION') = (challenge IS NOT NULL)),
    CHECK ((status = 'SUCCEEDED') = (receipt IS NOT NULL))
);
CREATE INDEX financial_operations_scope_order ON niusha_v3.financial_operations(customer_id,conversation_id,created_at DESC,operation_id);
CREATE TABLE niusha_v3.financial_events (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    client_event_id text NOT NULL,
    operation_id text NOT NULL,
    request_digest char(64) NOT NULL,
    action text NOT NULL CHECK (action IN ('PREPARE','REVISE','CONFIRM','CANCEL','AGENT_PREPARE','AGENT_REVISE')),
    result_status text NOT NULL,
    snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
    revision bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(customer_id,conversation_id,client_event_id),
    FOREIGN KEY(customer_id,conversation_id,operation_id) REFERENCES niusha_v3.financial_operations
);
