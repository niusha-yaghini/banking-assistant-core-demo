CREATE TABLE niusha_v3.bank_demo_sessions (token_hash char(64) PRIMARY KEY, customer_id text NOT NULL, expires_at timestamptz NOT NULL);
CREATE INDEX bank_demo_sessions_owner ON niusha_v3.bank_demo_sessions(customer_id);
