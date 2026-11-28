-- Optional expansion of the PostgreSQL synthetic demo after read_fixtures.sql.
-- Keep the base fixtures unchanged for single-card regression scenarios.
BEGIN;

ALTER TABLE cards
  ADD COLUMN IF NOT EXISTS cardholder_name text,
  ADD COLUMN IF NOT EXISTS brand text;

DO $$
BEGIN
  PERFORM a.id
  FROM accounts a JOIN users u ON u.id = a.user_id
  WHERE a.id = '10000000-0000-0000-0000-000000000001'
    AND u.id = '00000000-0000-0000-0000-000000000001'
    AND a.status = 'ACTIVE' AND u.status = 'ACTIVE'
  FOR SHARE OF a, u;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Active synthetic demo owner and account must already exist';
  END IF;
END
$$;

INSERT INTO cards (id, account_id, card_number, status, cardholder_name, brand)
SELECT v.id::uuid, '10000000-0000-0000-0000-000000000001',
       'synthetic-demo-card-' || v.suffix, 'ACTIVE',
       U&'\0646\06CC\0645\0627 \0628\0647\0631\0627\0645\06CC', 'SHETAB'
FROM (VALUES
  ('20000000-0000-0000-0000-000000000101', '6101'),
  ('20000000-0000-0000-0000-000000000102', '6102'),
  ('20000000-0000-0000-0000-000000000103', '6103'),
  ('20000000-0000-0000-0000-000000000104', '6104'),
  ('20000000-0000-0000-0000-000000000105', '6105')
) AS v(id, suffix)
ON CONFLICT (id) DO NOTHING;

DO $$
BEGIN
  IF (
    SELECT count(*)
    FROM cards c
    CROSS JOIN (VALUES ('6101'), ('6102'), ('6103'), ('6104'), ('6105')) AS v(suffix)
    WHERE c.id = ('20000000-0000-0000-0000-00000000010' || right(v.suffix, 1))::uuid
      AND c.account_id = '10000000-0000-0000-0000-000000000001'
      AND c.card_number = 'synthetic-demo-card-' || v.suffix
      AND c.status = 'ACTIVE' AND c.brand = 'SHETAB'
      AND c.cardholder_name = U&'\0646\06CC\0645\0627 \0628\0647\0631\0627\0645\06CC'
      AND NOT EXISTS (
        SELECT FROM cards other
        WHERE other.id <> c.id AND right(other.card_number, 4) = v.suffix
      )
  ) <> 5 THEN
    RAISE EXCEPTION 'Expected five distinct synthetic cards on the demo account';
  END IF;
END
$$;

COMMIT;
