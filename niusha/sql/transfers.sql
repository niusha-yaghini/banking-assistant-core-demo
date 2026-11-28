BEGIN;
CREATE TABLE IF NOT EXISTS recipients (
 id uuid PRIMARY KEY, owner_user_id uuid NOT NULL REFERENCES users(id),
 destination_account_id uuid NOT NULL REFERENCES accounts(id), destination_card_id uuid REFERENCES cards(id),
 display_alias text NOT NULL, normalized_alias text NOT NULL, status text NOT NULL DEFAULT 'ACTIVE',
 UNIQUE(owner_user_id,destination_card_id)
);
CREATE TABLE IF NOT EXISTS transaction_authorizations (
 id uuid PRIMARY KEY, operation_id uuid NOT NULL REFERENCES financial_operations(id),
 detail_revision bigint NOT NULL CHECK(detail_revision > 0),
 status text NOT NULL CHECK(status IN ('CONFIRMED','VERIFIED','CONSUMED','INVALIDATED')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(operation_id,detail_revision)
);
CREATE TABLE IF NOT EXISTS mock_otp_challenges (
 id uuid PRIMARY KEY, authorization_id uuid NOT NULL UNIQUE REFERENCES transaction_authorizations(id),
 verifier text NOT NULL, expires_at timestamptz NOT NULL,
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 3),
 status text NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','VERIFIED','EXHAUSTED','INVALIDATED'))
);
ALTER TABLE mock_otp_challenges ADD COLUMN IF NOT EXISTS attempt_receipts jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE TABLE IF NOT EXISTS transfers (
 id uuid PRIMARY KEY, operation_id uuid NOT NULL UNIQUE REFERENCES financial_operations(id),
 source_account_id uuid NOT NULL REFERENCES accounts(id), destination_account_id uuid NOT NULL REFERENCES accounts(id),
 source_card_id uuid REFERENCES cards(id), destination_card_id uuid REFERENCES cards(id),
 amount_irr bigint NOT NULL CHECK(amount_irr > 0),
 method text NOT NULL CHECK(method IN ('CARD_TO_CARD','ACCOUNT_TO_ACCOUNT')),
 executed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(source_account_id <> destination_account_id)
);
CREATE OR REPLACE FUNCTION niusha_transfer(
 action text, owner_id uuid, sid uuid, oid uuid, rev bigint, tid uuid,
 src uuid, dst uuid, irr bigint, aid uuid, cid uuid, digest text, rail text
) RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
 op financial_operations%ROWTYPE; auth transaction_authorizations%ROWTYPE; ch mock_otp_challenges%ROWTYPE;
 source_id uuid; destination_id uuid; source_mask text; destination_mask text;
 source_balance bigint; destination_balance bigint; recipient text; phase text; receipt jsonb;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM users WHERE id=owner_id AND status='ACTIVE') THEN
   RETURN jsonb_build_object('status','INVALID_SESSION');
 END IF;
 SELECT * INTO op FROM financial_operations WHERE id=oid AND user_id=owner_id FOR UPDATE;
 IF action='status' THEN
   IF op.id IS NULL THEN RETURN jsonb_build_object('status','NOT_FOUND'); END IF;
 ELSIF op.id IS NOT NULL AND op.session_reference<>sid THEN
   RETURN jsonb_build_object('status','NOT_FOUND');
 ELSIF op.id IS NOT NULL AND op.detail_revision<>rev THEN
   RETURN jsonb_build_object('status','REVISION_MISMATCH');
 END IF;

 IF action='prepare' AND (op.id IS NULL OR op.status='CORRECTION_PENDING') THEN
   IF irr IS NULL OR irr<=0 OR rail NOT IN ('CARD_TO_CARD','ACCOUNT_TO_ACCOUNT') THEN
     RETURN jsonb_build_object('status','INVALID_AMOUNT');
   END IF;
   IF rail='CARD_TO_CARD' THEN
     SELECT a.id INTO source_id FROM cards c JOIN accounts a ON a.id=c.account_id
       WHERE c.id=src AND a.user_id=owner_id AND c.status='ACTIVE' AND a.status='ACTIVE';
     SELECT a.id INTO destination_id FROM cards c JOIN accounts a ON a.id=c.account_id
       JOIN users u ON u.id=a.user_id WHERE c.id=dst AND c.status='ACTIVE' AND a.status='ACTIVE' AND u.status='ACTIVE';
   ELSE
     SELECT id INTO source_id FROM accounts WHERE id=src AND user_id=owner_id AND status='ACTIVE';
     SELECT a.id INTO destination_id FROM accounts a JOIN users u ON u.id=a.user_id
       WHERE a.id=dst AND a.status='ACTIVE' AND u.status='ACTIVE';
   END IF;
   IF source_id IS NULL OR destination_id IS NULL THEN RETURN jsonb_build_object('status','INELIGIBLE_RESOURCE'); END IF;
   IF source_id=destination_id THEN RETURN jsonb_build_object('status','SAME_ACCOUNT'); END IF;
   SELECT balance_irr INTO source_balance FROM accounts WHERE id=source_id;
   IF source_balance<irr THEN RETURN jsonb_build_object('status','INSUFFICIENT_FUNDS'); END IF;
   IF op.id IS NULL THEN
     INSERT INTO financial_operations(id,user_id,session_reference,task_reference,method,source_account_id,
       destination_account_id,source_card_id,destination_card_id,amount_irr,display_amount,display_currency,status)
     VALUES(oid,owner_id,sid,tid,rail,source_id,destination_id,CASE WHEN rail='CARD_TO_CARD' THEN src END,
       CASE WHEN rail='CARD_TO_CARD' THEN dst END,irr,irr,'IRR','PREPARED')
     ON CONFLICT (id) DO NOTHING RETURNING * INTO op;
     IF op.id IS NULL THEN RETURN jsonb_build_object('status','RETRY'); END IF;
   ELSE
     UPDATE financial_operations SET method=rail,source_account_id=source_id,destination_account_id=destination_id,
       source_card_id=CASE WHEN rail='CARD_TO_CARD' THEN src END,destination_card_id=CASE WHEN rail='CARD_TO_CARD' THEN dst END,
       amount_irr=irr,display_amount=irr,display_currency='IRR',status='PREPARED'
       WHERE id=oid RETURNING * INTO op;
   END IF;
 ELSIF op.id IS NULL THEN
   RETURN jsonb_build_object('status','NOT_FOUND');
 ELSIF action='prepare' THEN
   IF op.method IS DISTINCT FROM rail OR op.amount_irr IS DISTINCT FROM irr
      OR coalesce(op.source_card_id,op.source_account_id) IS DISTINCT FROM src
      OR coalesce(op.destination_card_id,op.destination_account_id) IS DISTINCT FROM dst THEN
     RETURN jsonb_build_object('status','REJECTED');
   END IF;
 ELSIF action='correct' AND op.status IN ('PREPARED','CONFIRMED','AUTHORIZED') THEN
   UPDATE mock_otp_challenges SET status='INVALIDATED' WHERE authorization_id IN
     (SELECT id FROM transaction_authorizations WHERE operation_id=oid AND detail_revision=rev);
   UPDATE transaction_authorizations SET status='INVALIDATED' WHERE operation_id=oid AND detail_revision=rev;
   UPDATE financial_operations SET detail_revision=rev+1,status='CORRECTION_PENDING' WHERE id=oid RETURNING * INTO op;
 ELSIF action='cancel' AND op.status IN ('PREPARED','CONFIRMED','AUTHORIZED','CORRECTION_PENDING') THEN
   UPDATE mock_otp_challenges SET status='INVALIDATED' WHERE authorization_id IN
     (SELECT id FROM transaction_authorizations WHERE operation_id=oid AND detail_revision=rev);
   UPDATE transaction_authorizations SET status='INVALIDATED' WHERE operation_id=oid AND detail_revision=rev;
   UPDATE financial_operations SET status='CANCELLED',finalized_at=clock_timestamp() WHERE id=oid RETURNING * INTO op;
 ELSIF action='confirm' AND op.status='PREPARED' THEN
   IF op.amount_irr IS DISTINCT FROM irr OR coalesce(op.source_card_id,op.source_account_id) IS DISTINCT FROM src
     OR coalesce(op.destination_card_id,op.destination_account_id) IS DISTINCT FROM dst THEN
     RETURN jsonb_build_object('status','REVISION_MISMATCH');
   END IF;
   INSERT INTO transaction_authorizations(id,operation_id,detail_revision,status) VALUES(aid,oid,rev,'CONFIRMED');
   INSERT INTO mock_otp_challenges(id,authorization_id,verifier,expires_at)
     VALUES(cid,aid,digest,clock_timestamp()+interval '120 seconds');
   UPDATE financial_operations SET status='CONFIRMED' WHERE id=oid RETURNING * INTO op;
 ELSIF action='verify' AND op.status IN ('CONFIRMED','AUTHORIZED','SUCCEEDED') THEN
   SELECT * INTO auth FROM transaction_authorizations WHERE operation_id=oid AND detail_revision=rev FOR UPDATE;
   SELECT * INTO ch FROM mock_otp_challenges WHERE id=cid AND authorization_id=auth.id FOR UPDATE;
   IF ch.id IS NULL THEN RETURN jsonb_build_object('status','INVALID_CHALLENGE'); END IF;
   IF ch.status='VERIFIED' AND ch.verifier=digest AND op.status IN ('AUTHORIZED','SUCCEEDED') THEN
     RETURN jsonb_build_object('status',op.status,'operation_id',oid,'detail_revision',rev,'amount_irr',op.amount_irr);
   END IF;
   receipt := ch.attempt_receipts->tid::text;
   IF receipt IS NOT NULL THEN
     RETURN CASE WHEN receipt->>'digest'=digest THEN jsonb_build_object('status',receipt->>'status')
                 ELSE jsonb_build_object('status','INVALID_CHALLENGE') END;
   END IF;
   IF ch.expires_at<=clock_timestamp() THEN RETURN jsonb_build_object('status','OTP_EXPIRED'); END IF;
   IF ch.status<>'ACTIVE' OR op.status<>'CONFIRMED' THEN RETURN jsonb_build_object('status','INVALID_CHALLENGE'); END IF;
   IF ch.verifier<>digest THEN
     phase := CASE WHEN ch.attempts=2 THEN 'OTP_EXHAUSTED' ELSE 'OTP_INCORRECT' END;
     UPDATE mock_otp_challenges SET attempts=attempts+1,status=CASE WHEN attempts=2 THEN 'EXHAUSTED' ELSE status END,
       attempt_receipts=attempt_receipts || jsonb_build_object(tid::text,jsonb_build_object('digest',digest,'status',phase))
       WHERE id=cid;
     RETURN jsonb_build_object('status',phase);
   END IF;
   UPDATE mock_otp_challenges SET status='VERIFIED' WHERE id=cid;
   UPDATE transaction_authorizations SET status='VERIFIED' WHERE id=auth.id;
   UPDATE financial_operations SET status='AUTHORIZED' WHERE id=oid RETURNING * INTO op;
 ELSIF action='execute' AND op.status='AUTHORIZED' THEN
   SELECT * INTO auth FROM transaction_authorizations WHERE operation_id=oid AND detail_revision=rev FOR UPDATE;
   IF auth.id IS NULL OR auth.status<>'VERIFIED' OR NOT EXISTS(
     SELECT 1 FROM mock_otp_challenges WHERE authorization_id=auth.id AND status='VERIFIED' AND expires_at>clock_timestamp()) THEN
     RETURN jsonb_build_object('status','OTP_REQUIRED');
   END IF;
   PERFORM id FROM accounts WHERE id IN (op.source_account_id,op.destination_account_id) ORDER BY id FOR UPDATE;
   IF op.method='CARD_TO_CARD' THEN
     PERFORM id FROM cards WHERE id IN (op.source_card_id,op.destination_card_id) ORDER BY id FOR UPDATE;
   END IF;
   SELECT balance_irr INTO source_balance FROM accounts
     WHERE id=op.source_account_id AND user_id=owner_id AND status='ACTIVE';
   SELECT a.balance_irr INTO destination_balance FROM accounts a JOIN users u ON u.id=a.user_id
     WHERE a.id=op.destination_account_id AND a.status='ACTIVE' AND u.status='ACTIVE';
   IF source_balance IS NULL OR destination_balance IS NULL OR source_balance<op.amount_irr
     OR destination_balance>9223372036854775807-op.amount_irr OR op.source_account_id=op.destination_account_id
     OR (op.method='CARD_TO_CARD' AND (
       NOT EXISTS(SELECT 1 FROM cards WHERE id=op.source_card_id AND account_id=op.source_account_id AND status='ACTIVE')
       OR NOT EXISTS(SELECT 1 FROM cards WHERE id=op.destination_card_id AND account_id=op.destination_account_id AND status='ACTIVE')
     )) THEN
     UPDATE transaction_authorizations SET status='CONSUMED' WHERE id=auth.id;
     UPDATE financial_operations SET status='FAILED',outcome_code='EXECUTION_VALIDATION_FAILED',
       finalized_at=clock_timestamp() WHERE id=oid RETURNING * INTO op;
   ELSE
     UPDATE accounts SET balance_irr=balance_irr-op.amount_irr WHERE id=op.source_account_id;
     UPDATE accounts SET balance_irr=balance_irr+op.amount_irr WHERE id=op.destination_account_id;
     INSERT INTO transfers(id,operation_id,source_account_id,destination_account_id,source_card_id,destination_card_id,amount_irr,method)
       VALUES(oid,oid,op.source_account_id,op.destination_account_id,op.source_card_id,op.destination_card_id,op.amount_irr,op.method);
     UPDATE transaction_authorizations SET status='CONSUMED' WHERE id=auth.id;
     UPDATE financial_operations SET status='SUCCEEDED',finalized_at=clock_timestamp() WHERE id=oid RETURNING * INTO op;
   END IF;
 ELSIF action NOT IN ('status','cancel','execute') OR
       (action='execute' AND op.status NOT IN ('SUCCEEDED','FAILED','CANCELLED')) THEN
   RETURN jsonb_build_object('status','INVALID_STATE');
 END IF;

 phase := op.status;
 SELECT concat(repeat(chr(8226),4),' ',right(coalesce(c.card_number,a.account_number),4)) INTO source_mask
   FROM accounts a LEFT JOIN cards c ON c.id=op.source_card_id WHERE a.id=op.source_account_id;
 SELECT concat(repeat(chr(8226),4),' ',right(coalesce(c.card_number,a.account_number),4)),u.display_name
   INTO destination_mask,recipient FROM accounts a JOIN users u ON u.id=a.user_id
   LEFT JOIN cards c ON c.id=op.destination_card_id WHERE a.id=op.destination_account_id;
 RETURN jsonb_build_object('status',phase,'operation_id',op.id,'detail_revision',op.detail_revision,
   'amount_irr',op.amount_irr,'source_display',source_mask,'destination_display',destination_mask,
   'recipient_display',recipient,'operation_type',op.method);
END;
$$;
COMMIT;
