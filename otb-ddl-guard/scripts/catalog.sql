\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = pg_catalog;
SET LOCAL statement_timeout = '5s';

WITH relation AS (
    SELECT c.oid, c.relkind, c.relpersistence
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = :'schema' AND c.relname = :'table' AND c.relkind IN ('r', 'p')
), columns AS (
    SELECT a.attname, jsonb_build_object(
        'position', row_number() OVER (ORDER BY a.attnum),
        'type', format_type(a.atttypid, a.atttypmod),
        'not_null', a.attnotnull, 'default', pg_get_expr(d.adbin, d.adrelid),
        'identity', COALESCE(to_jsonb(a)->>'attidentity', ''),
        'collation', n.nspname || '.' || col.collname
    ) AS signature
    FROM relation r JOIN pg_attribute a ON a.attrelid = r.oid
    LEFT JOIN pg_attrdef d ON d.adrelid = r.oid AND d.adnum = a.attnum
    LEFT JOIN pg_collation col ON col.oid = a.attcollation
    LEFT JOIN pg_namespace n ON n.oid = col.collnamespace
    WHERE a.attnum > 0 AND NOT a.attisdropped
), constraints AS (
    SELECT c.conname, jsonb_build_object(
        'type', c.contype::text, 'definition', pg_get_constraintdef(c.oid),
        'validated', c.convalidated, 'deferrable', c.condeferrable,
        'initially_deferred', c.condeferred
    ) AS signature
    FROM relation r JOIN pg_constraint c ON c.conrelid = r.oid
), indexes AS (
    SELECT c.relname, jsonb_build_object(
        'method', am.amname, 'primary', i.indisprimary, 'unique', i.indisunique,
        'valid', i.indisvalid, 'ready', i.indisready,
        'predicate', pg_get_expr(i.indpred, i.indrelid), 'order_flags', i.indoption::text,
        'keys', ARRAY(SELECT pg_get_indexdef(i.indexrelid, pos, false)
                      FROM generate_series(1, i.indnatts) AS key_position(pos) ORDER BY pos),
        'operator_classes', ARRAY(
            SELECT n.nspname || '.' || op.opcname
            FROM unnest(i.indclass::oid[]) WITH ORDINALITY AS k(id, ord)
            JOIN pg_opclass op ON op.oid = k.id
            JOIN pg_namespace n ON n.oid = op.opcnamespace ORDER BY k.ord),
        'collations', ARRAY(
            SELECT n.nspname || '.' || col.collname
            FROM unnest(i.indcollation::oid[]) WITH ORDINALITY AS k(id, ord)
            LEFT JOIN pg_collation col ON col.oid = k.id
            LEFT JOIN pg_namespace n ON n.oid = col.collnamespace ORDER BY k.ord)
    ) AS signature
    FROM relation r JOIN pg_index i ON i.indrelid = r.oid
    JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_am am ON am.oid = c.relam
)
SELECT jsonb_build_object(
    'node', current_setting('pgxc_node_name', true), 'database', current_database(),
    'table', (SELECT jsonb_build_object(
        'relation', jsonb_build_object('table', jsonb_build_object(
            'kind', relkind::text, 'persistence', relpersistence::text)),
        'columns', COALESCE((SELECT jsonb_object_agg(attname, signature) FROM columns), '{}'::jsonb),
        'constraints', COALESCE((SELECT jsonb_object_agg(conname, signature) FROM constraints), '{}'::jsonb),
        'indexes', COALESCE((SELECT jsonb_object_agg(relname, signature) FROM indexes), '{}'::jsonb)
    ) FROM relation)
);
COMMIT;
