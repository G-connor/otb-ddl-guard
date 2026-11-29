\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA :"expected_schema";
CREATE SCHEMA :"candidate_schema";
CREATE TABLE :"expected_schema".orders (
    tenant_id integer NOT NULL,
    order_id bigint NOT NULL,
    total_cents bigint NOT NULL DEFAULT 0,
    state text NOT NULL DEFAULT 'open',
    CONSTRAINT orders_pkey PRIMARY KEY (tenant_id, order_id),
    CONSTRAINT orders_state_check CHECK (state IN ('open', 'closed'))
) DISTRIBUTE BY SHARD(tenant_id) TO GROUP default_group;
CREATE INDEX orders_open_amount_idx ON :"expected_schema".orders (tenant_id, total_cents DESC)
WHERE state = 'open';

CREATE TABLE :"candidate_schema".orders (
    tenant_id integer NOT NULL,
    order_id bigint NOT NULL,
    total_cents integer NOT NULL DEFAULT 1,
    state text NOT NULL DEFAULT 'open',
    CONSTRAINT orders_pkey PRIMARY KEY (tenant_id, order_id),
    CONSTRAINT orders_state_check CHECK (state IN ('open', 'closed', 'paused'))
) DISTRIBUTE BY SHARD(tenant_id) TO GROUP default_group;
COMMIT;
