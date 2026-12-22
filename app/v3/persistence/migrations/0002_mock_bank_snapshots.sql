CREATE TABLE niusha_v3.mock_bank_snapshots (
    customer_id text PRIMARY KEY REFERENCES niusha_v3.demo_identities(customer_id),
    fixture_version integer NOT NULL CHECK (fixture_version = 1),
    as_of date NOT NULL,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    seeded_at timestamptz NOT NULL DEFAULT now()
);
