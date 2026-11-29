"""Assert that the live cases observed the intended catalog states."""

import json
from pathlib import Path
import sys


folder = Path(sys.argv[1])


def load(name):
    return json.loads((folder / f"{name}.json").read_text())


match = load("01_cross_node_match")
assert match["status"] == "same"
assert [r["outcome"] for r in match["candidates"]] == ["same", "same"]
assert len({match["reference"]["node"], *(r["node"] for r in match["candidates"])}) == 3

drift = load("02_release_drift")
assert drift["status"] == "drift" and drift["drift_found"]
assert drift["candidates"][0]["changes"] == [
    {"area": "columns", "name": "total_cents", "kind": "changed", "fields": ["default", "type"]},
    {"area": "constraints", "name": "orders_state_check", "kind": "changed", "fields": ["definition"]},
    {"area": "indexes", "name": "orders_open_amount_idx", "kind": "missing"},
]

mixed = load("03_missing_and_offline")
assert mixed["status"] == "incomplete" and mixed["drift_found"]
found, missing, offline = mixed["candidates"]
assert found["outcome"] == "drift"
assert missing["changes"] == [{"area": "relation", "name": "table", "kind": "missing"}]
assert offline["outcome"] == "unavailable" and offline["error"] == "connection_failed"

repair = load("04_repair_recheck")
assert repair["status"] == "same"
assert [r["outcome"] for r in repair["candidates"]] == ["same"] * 3
print("All four live cases passed.")
