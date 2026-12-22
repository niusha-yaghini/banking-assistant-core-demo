CREATE SCHEMA IF NOT EXISTS niusha_v3;
CREATE TABLE IF NOT EXISTS niusha_v3.schema_migrations (
    version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE niusha_v3.demo_identities (
    token_hash char(64) PRIMARY KEY,
    customer_id text UNIQUE NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE TABLE niusha_v3.conversations (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 160),
    status text NOT NULL CHECK (status IN ('ACTIVE','ARCHIVED','DELETED')),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    last_message_at timestamptz,
    message_count bigint NOT NULL DEFAULT 0 CHECK (message_count >= 0),
    state_version bigint NOT NULL DEFAULT 0 CHECK (state_version >= 0),
    PRIMARY KEY (customer_id, conversation_id)
);
CREATE INDEX conversations_owner_order ON niusha_v3.conversations
    (customer_id, updated_at DESC, conversation_id DESC) WHERE status = 'ACTIVE';
CREATE TABLE niusha_v3.conversation_states (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    version bigint NOT NULL CHECK (version >= 0),
    last_event_sequence bigint NOT NULL CHECK (last_event_sequence >= 0),
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    PRIMARY KEY (customer_id, conversation_id),
    FOREIGN KEY (customer_id, conversation_id) REFERENCES niusha_v3.conversations
);
CREATE TABLE niusha_v3.messages (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    message_id text NOT NULL,
    role text NOT NULL CHECK (role IN ('user','assistant')),
    content text NOT NULL CHECK (length(content) BETWEEN 1 AND 16000),
    created_at timestamptz NOT NULL,
    run_id text,
    response_id text,
    client_message_id text,
    PRIMARY KEY (customer_id, conversation_id, message_id),
    UNIQUE (customer_id, conversation_id, client_message_id),
    FOREIGN KEY (customer_id, conversation_id) REFERENCES niusha_v3.conversations
);
CREATE INDEX messages_scope_order ON niusha_v3.messages
    (customer_id, conversation_id, created_at DESC, message_id DESC);
CREATE TABLE niusha_v3.runs (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    run_id text NOT NULL,
    message_id text NOT NULL,
    status text NOT NULL CHECK (status IN ('QUEUED','RUNNING','WAITING_FOR_INPUT','COMPLETED','FAILED','CANCELLED')),
    version bigint NOT NULL CHECK (version >= 0),
    created_at timestamptz NOT NULL,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    PRIMARY KEY (customer_id, conversation_id, run_id),
    FOREIGN KEY (customer_id, conversation_id, message_id) REFERENCES niusha_v3.messages
);
CREATE UNIQUE INDEX one_active_run ON niusha_v3.runs (customer_id, conversation_id)
    WHERE status IN ('QUEUED','RUNNING');
ALTER TABLE niusha_v3.messages ADD CONSTRAINT message_run_scope_fk
    FOREIGN KEY (customer_id, conversation_id, run_id) REFERENCES niusha_v3.runs
    DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE niusha_v3.events (
    customer_id text NOT NULL,
    conversation_id text NOT NULL,
    sequence bigint NOT NULL CHECK (sequence > 0),
    event_id text NOT NULL UNIQUE,
    type text NOT NULL,
    run_id text,
    trace_id text,
    node_id text,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    timestamp timestamptz NOT NULL,
    PRIMARY KEY (customer_id, conversation_id, sequence),
    FOREIGN KEY (customer_id, conversation_id) REFERENCES niusha_v3.conversations,
    FOREIGN KEY (customer_id, conversation_id, run_id) REFERENCES niusha_v3.runs
);
CREATE TABLE niusha_v3.outbox_events (
    event_id text PRIMARY KEY REFERENCES niusha_v3.events(event_id),
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
