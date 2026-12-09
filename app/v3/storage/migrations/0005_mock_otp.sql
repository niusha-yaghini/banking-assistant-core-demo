ALTER TABLE niusha_v3.financial_operations ADD COLUMN otp_digest char(64);
ALTER TABLE niusha_v3.financial_operations ADD COLUMN otp_expires_at timestamptz;
ALTER TABLE niusha_v3.financial_operations ADD COLUMN otp_attempts integer NOT NULL DEFAULT 0 CHECK (otp_attempts BETWEEN 0 AND 5);
ALTER TABLE niusha_v3.financial_operations ADD CHECK ((otp_digest IS NULL) = (otp_expires_at IS NULL));
