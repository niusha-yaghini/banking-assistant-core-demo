BEGIN;
INSERT INTO users(id,display_name) VALUES
('00000000-0000-0000-0000-000000000011',U&'\0639\0644\06CC \0631\0636\0627\06CC\06CC'),
('00000000-0000-0000-0000-000000000012',U&'\0639\0644\06CC \0627\062D\0645\062F\06CC') ON CONFLICT DO NOTHING;
INSERT INTO accounts(id,user_id,account_number,balance_irr) VALUES
('10000000-0000-0000-0000-000000000011','00000000-0000-0000-0000-000000000011','synthetic-4110',5000000),
('10000000-0000-0000-0000-000000000012','00000000-0000-0000-0000-000000000012','synthetic-5550',5000000)
ON CONFLICT DO NOTHING;
INSERT INTO cards(id,account_id,card_number) VALUES
('20000000-0000-0000-0000-000000000011','10000000-0000-0000-0000-000000000011','4111111111111111'),
('20000000-0000-0000-0000-000000000012','10000000-0000-0000-0000-000000000012','5555555555554444')
ON CONFLICT DO NOTHING;
INSERT INTO recipients(id,owner_user_id,destination_account_id,destination_card_id,display_alias,normalized_alias)
SELECT gen_random_uuid(), o.id, a.id, c.id,u.display_name,U&'\0639\0644\06CC'
 FROM users o CROSS JOIN cards c JOIN accounts a ON a.id=c.account_id JOIN users u ON u.id=a.user_id
 WHERE (o.id='00000000-0000-0000-0000-000000000001' AND right(c.card_number,4)='1111')
 OR (o.id='00000000-0000-0000-0000-000000000003' AND c.card_number IN ('4111111111111111','5555555555554444'))
 ON CONFLICT DO NOTHING;
INSERT INTO financial_operations(id,user_id,session_reference,task_reference,method,source_account_id,destination_account_id,
 source_card_id,destination_card_id,amount_irr,display_amount,display_currency,status,finalized_at)
SELECT v.id::uuid,a.user_id,v.id::uuid,v.id::uuid,'CARD_TO_CARD',a.id,d.account_id,s.id,d.id,
 10000,10000,'IRR','SUCCEEDED',v.ts::timestamptz
 FROM (VALUES ('30000000-0000-0000-0000-000000000011','1200','1111','2026-11-10T10:00:00Z'),
 ('30000000-0000-0000-0000-000000000012','3201','1111','2026-11-09T10:00:00Z'),
 ('30000000-0000-0000-0000-000000000013','3201','4444','2026-11-08T10:00:00Z')) v(id,src,dst,ts)
 JOIN cards s ON right(s.card_number,4)=v.src JOIN accounts a ON a.id=s.account_id
 JOIN cards d ON right(d.card_number,4)=v.dst ON CONFLICT DO NOTHING;
INSERT INTO transfers(id,operation_id,source_account_id,destination_account_id,source_card_id,destination_card_id,amount_irr,method,executed_at)
SELECT id,id,source_account_id,destination_account_id,source_card_id,destination_card_id,amount_irr,method,finalized_at
 FROM financial_operations WHERE status='SUCCEEDED' AND finalized_at IS NOT NULL ON CONFLICT DO NOTHING;
COMMIT;
