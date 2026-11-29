\set ON_ERROR_STOP on
BEGIN;
ALTER TABLE :"candidate_schema".orders ALTER COLUMN total_cents DROP DEFAULT;
ALTER TABLE :"candidate_schema".orders ALTER COLUMN total_cents TYPE bigint;
ALTER TABLE :"candidate_schema".orders ALTER COLUMN total_cents SET DEFAULT 0;
ALTER TABLE :"candidate_schema".orders DROP CONSTRAINT orders_state_check;
ALTER TABLE :"candidate_schema".orders ADD CONSTRAINT orders_state_check CHECK (state IN ('open', 'closed'));
CREATE INDEX orders_open_amount_idx ON :"candidate_schema".orders (tenant_id, total_cents DESC)
WHERE state = 'open';
COMMIT;
