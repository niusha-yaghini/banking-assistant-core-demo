ALTER TABLE niusha_v3.financial_operations ADD COLUMN IF NOT EXISTS sequence_tail jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE niusha_v3.financial_operations ADD COLUMN IF NOT EXISTS next_operation_id text;
ALTER TABLE niusha_v3.financial_operations ADD CONSTRAINT financial_sequence_tail_shape CHECK (jsonb_typeof(sequence_tail)='array' AND jsonb_array_length(sequence_tail)<=4);
