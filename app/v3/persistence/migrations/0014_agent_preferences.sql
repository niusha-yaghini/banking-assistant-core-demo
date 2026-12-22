CREATE TABLE niusha_v3.agent_preferences (
    customer_id text PRIMARY KEY,
    revision bigint NOT NULL CHECK (revision > 0),
    preferences jsonb NOT NULL CHECK (jsonb_typeof(preferences) = 'object'),
    updated_at timestamptz NOT NULL DEFAULT now()
);
