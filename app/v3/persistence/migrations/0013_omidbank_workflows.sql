ALTER TABLE niusha_v3.remote_dispatch
    ADD COLUMN guard_digest char(64),
    DROP CONSTRAINT remote_dispatch_status_check,
    ADD CONSTRAINT remote_dispatch_status_check CHECK (status IN
        ('DISPATCHING','ACKNOWLEDGED','UNKNOWN','SUCCEEDED','FAILED'));
ALTER TABLE niusha_v3.financial_operations
    DROP CONSTRAINT financial_operations_status_check,
    ADD CONSTRAINT financial_operations_status_check CHECK (status IN
        ('WAITING_INPUT','AWAITING_CONFIRMATION','SUCCEEDED','FAILED','CANCELLED',
         'EXPIRED','INVALIDATED','PARTIAL','FAILED_BATCH','DISPATCHING','UNKNOWN')),
    DROP CONSTRAINT financial_sequence_tail_shape,
    ADD CONSTRAINT financial_sequence_tail_shape CHECK
        (jsonb_typeof(sequence_tail)='array' AND jsonb_array_length(sequence_tail)<=11);
CREATE INDEX remote_dispatch_unresolved ON niusha_v3.remote_dispatch(customer_id,conversation_id)
    WHERE status IN ('DISPATCHING','UNKNOWN','ACKNOWLEDGED');
