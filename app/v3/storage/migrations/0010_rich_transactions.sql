ALTER TABLE niusha_v3.mock_bank_snapshots DROP CONSTRAINT mock_bank_snapshots_fixture_version_check;
ALTER TABLE niusha_v3.mock_bank_snapshots ADD CONSTRAINT mock_bank_snapshots_fixture_version_check CHECK (fixture_version IN (1,2,3,4,5));
