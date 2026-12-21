ALTER TABLE niusha_v3.financial_operations DROP CONSTRAINT financial_operations_status_check;
ALTER TABLE niusha_v3.financial_operations DROP CONSTRAINT financial_operations_check1;
ALTER TABLE niusha_v3.financial_operations ADD CONSTRAINT financial_operations_status_check CHECK (status IN ('WAITING_INPUT','AWAITING_CONFIRMATION','SUCCEEDED','FAILED','CANCELLED','EXPIRED','INVALIDATED','PARTIAL','FAILED_BATCH'));
ALTER TABLE niusha_v3.financial_operations ADD CONSTRAINT financial_operations_receipt_check CHECK ((status IN ('SUCCEEDED','PARTIAL','FAILED_BATCH')) = (receipt IS NOT NULL));
