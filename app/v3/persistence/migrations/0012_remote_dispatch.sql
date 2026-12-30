CREATE TABLE niusha_v3.remote_dispatch (
 customer_id text NOT NULL,
 conversation_id text NOT NULL,
 operation_id text NOT NULL,
 request_digest char(64) NOT NULL,
 operation text NOT NULL,
 status text NOT NULL CHECK (status IN ('DISPATCHING','ACKNOWLEDGED','UNKNOWN')),
 transaction_id text,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY (customer_id, conversation_id, operation_id),
 FOREIGN KEY (customer_id, conversation_id) REFERENCES niusha_v3.conversations(customer_id, conversation_id)
);
