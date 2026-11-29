---
name: otb-ddl-guard
description: Check one OpenTenBase table for column, constraint, and index differences across nodes or deployment schemas. Use after a DDL rollout or to compare a staging copy against an approved baseline.
---

# OpenTenBase DDL rollout verification

Use one known-good reference and at least one candidate. Obtain the exact table, schema names, and libpq service aliases from the operator or project configuration. Services should name the intended CN or DN. Keep credentials in the existing libpq configuration.

Run from this skill directory:

```bash
python3 scripts/otb_ddl_guard.py --table orders \
  --reference cn=otb_cn:orders_service \
  --candidate dn1=otb_dn1:orders_service \
  --candidate dn2=otb_dn2:orders_service
```

Each target takes the form `LABEL=SERVICE:SCHEMA`. Check the returned `node` names against the requested endpoints before concluding that multiple nodes were checked. Read both `status` and `drift_found`:

- `0` / `same`: all requested candidates agree on the checked definitions.
- `1` / `drift`: list the affected targets, objects, and changed fields. A missing candidate table counts as verified drift when the reference exists.
- `2` / `incomplete`: identify the unavailable target or missing reference. Report confirmed differences as well when `drift_found` is true.
- `64`: correct the invocation before interpreting results.

When a deployment is still running, recheck after the schema change settles. The CLI reads system catalogs. Keep any proposed remediation separate from the verification.
