#!/usr/bin/env bash
set -euo pipefail

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tool="$here/../otb-ddl-guard/scripts/otb_ddl_guard.py"
psql_bin=${OTB_PSQL:-psql}
demo_dir=${1:-"$here/results"}
run_name=${2:-$(date +%Y%m%d_%H%M%S)}
[[ "$run_name" =~ ^[a-zA-Z0-9_]{1,24}$ ]]
expected_schema="ddl_guard_${run_name}_expected"
candidate_schema="ddl_guard_${run_name}_candidate"
missing_schema="ddl_guard_${run_name}_absent"
mkdir -p "$demo_dir"

apply_fixture() {
    local phase=$1
    printf '\n$ psql [otb_cn] -f %s.sql\n' "$phase"
    PGSERVICE=otb_cn "$psql_bin" -Xw -v ON_ERROR_STOP=1 \
        -v "expected_schema=$expected_schema" -v "candidate_schema=$candidate_schema" \
        -f "$here/$phase.sql"
}

check() {
    local case_name=$1 expected=$2 actual
    shift 2
    printf '\n[%s]\n' "$case_name"
    printf '$ otb_ddl_guard.py --table orders --reference CN=otb_cn:%s' "$expected_schema"
    printf ' %s' "$@"
    printf '\n'
    if python3 "$tool" --table orders --reference "CN=otb_cn:$expected_schema" \
        --psql "$psql_bin" "$@" > "$demo_dir/$case_name.json"; then
        actual=0
    else
        actual=$?
    fi
    printf 'Exit status: %s (expected %s)\n' "$actual" "$expected"
    [[ "$actual" == "$expected" ]]
    python3 - "$demo_dir/$case_name.json" <<'PY'
import json
from pathlib import Path
import sys

report = json.loads(Path(sys.argv[1]).read_text())
print(f"{report['status']} | drift_found={report['drift_found']}")
for result in report['candidates']:
    print(f"  {result['label']} ({result.get('node', '?')}): {result['outcome']}", result.get('error', ''))
    for change in result.get('changes', []):
        detail = ', '.join(change.get('fields', []))
        print(f"    {change['area']}.{change['name']}: {change['kind']}", detail)
PY
}

printf 'OpenTenBase DDL release verification | %s\n' "$(date '+%F %T %Z')"
apply_fixture setup
check 01_cross_node_match 0 \
    --candidate "DN1=otb_dn1:$expected_schema" --candidate "DN2=otb_dn2:$expected_schema"
check 02_release_drift 1 --candidate "RELEASE=otb_cn:$candidate_schema"
check 03_missing_and_offline 2 --candidate "RELEASE=otb_cn:$candidate_schema" \
    --candidate "NO_TABLE=otb_dn1:$missing_schema" --candidate "OFFLINE=otb_down:$candidate_schema"
apply_fixture repair
check 04_repair_recheck 0 --candidate "RELEASE=otb_cn:$candidate_schema" \
    --candidate "DN1=otb_dn1:$candidate_schema" --candidate "DN2=otb_dn2:$candidate_schema"
python3 "$here/verify_live.py" "$demo_dir"
