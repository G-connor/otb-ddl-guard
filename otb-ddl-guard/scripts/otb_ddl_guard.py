#!/usr/bin/env python3
"""Compare the definition of one table across OpenTenBase endpoints."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys


CATALOG_SQL = Path(__file__).with_name("catalog.sql")
GROUPS = ("relation", "columns", "constraints", "indexes")
ENDPOINT_NAME = re.compile(r"[A-Za-z0-9_.-]+")
EXIT_CODES = {"same": 0, "drift": 1, "incomplete": 2}


@dataclass(frozen=True)
class Target:
    label: str
    service: str
    schema: str


class CatalogError(Exception):
    """A stable machine-readable reason for an incomplete catalog check."""


def identifier(value):
    if not value or len(value.encode("utf-8")) > 63 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise argparse.ArgumentTypeError("expected a PostgreSQL identifier of 1–63 UTF-8 bytes")
    return value


def target_arg(value):
    label, equals, remainder = value.partition("=")
    service, colon, schema = remainder.partition(":")
    if not equals or not colon or not ENDPOINT_NAME.fullmatch(label) or not ENDPOINT_NAME.fullmatch(service):
        raise argparse.ArgumentTypeError("expected LABEL=LIBPQ_SERVICE:SCHEMA")
    return Target(label, service, identifier(schema))


def decode_catalog(text):
    try:
        payload = json.loads(text)
        if not isinstance(payload["node"], str) or not payload["node"]:
            raise ValueError("node identity missing")
        if not isinstance(payload["database"], str) or not payload["database"]:
            raise ValueError("database identity missing")
        table = payload["table"]
        if table is not None and (
            not isinstance(table, dict) or set(table) != set(GROUPS)
            or any(not isinstance(group, dict) or any(not isinstance(item, dict) for item in group.values())
                   for group in table.values())
        ):
            raise ValueError("catalog sections missing")
        return payload
    except (KeyError, TypeError, ValueError) as error:
        raise CatalogError("invalid_catalog_output") from error


def read_catalog(target, table, psql, timeout):
    env = os.environ.copy()
    # Connection identity comes from the named service.
    for key in ("PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGUSER", "PGOPTIONS"):
        env.pop(key, None)
    env.update(PGSERVICE=target.service, PGCLIENTENCODING="UTF8", PGCONNECT_TIMEOUT="5")
    args = [psql, "-XAtqw", "-v", "ON_ERROR_STOP=1", "-v", f"schema={target.schema}",
            "-v", f"table={table}", "-f", str(CATALOG_SQL)]
    try:
        result = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout)
    except FileNotFoundError as error:
        raise CatalogError("psql_not_found") from error
    except subprocess.TimeoutExpired as error:
        raise CatalogError("timeout") from error
    except OSError as error:
        raise CatalogError("psql_start_failed") from error
    if result.returncode:
        codes = {2: "connection_failed", 3: "catalog_query_failed"}
        raise CatalogError(codes.get(result.returncode, "psql_failed"))
    return decode_catalog(result.stdout)


def compare(reference, candidate):
    if candidate is None:
        return [{"area": "relation", "name": "table", "kind": "missing"}]
    changes = []
    for area in GROUPS:
        expected, actual = reference[area], candidate[area]
        for name in sorted(expected.keys() | actual.keys()):
            item = {"area": area, "name": name}
            if name not in actual:
                changes.append(dict(item, kind="missing"))
            elif name not in expected:
                changes.append(dict(item, kind="unexpected"))
            elif (old := expected[name]) != (new := actual[name]):
                fields = sorted(key for key in old.keys() | new.keys()
                                if old.get(key) != new.get(key) or (key in old) != (key in new))
                changes.append(dict(item, kind="changed", fields=fields))
    return changes


def verify(reference, candidates, table, psql, timeout, fetch=read_catalog):
    def collect(target):
        record = {"label": target.label, "schema": target.schema}
        try:
            data = fetch(target, table, psql, timeout)
        except CatalogError as error:
            return dict(record, outcome="unavailable", error=str(error)), None
        return dict(record, node=data["node"], database=data["database"]), data["table"]

    baseline, expected = collect(reference)
    if "outcome" not in baseline:
        if expected is None:
            baseline.update(outcome="unavailable", error="reference_table_missing")
        else:
            baseline["outcome"] = "baseline"
    results = []
    for target in candidates:
        record, actual = collect(target)
        if "outcome" not in record:
            if expected is None:
                record["outcome"] = "not_compared"
            else:
                changes = compare(expected, actual)
                record.update(outcome="drift" if changes else "same", changes=changes)
        results.append(record)

    drift = any(r["outcome"] == "drift" for r in results)
    incomplete = expected is None or any(r["outcome"] == "unavailable" for r in results)
    status = "incomplete" if incomplete else "drift" if drift else "same"
    return {"report_version": 1, "status": status, "drift_found": drift, "table": table,
            "reference": baseline, "candidates": results}


def show_text(report):
    print(f"{report['status'].upper()} | table {report['table']} | drift_found={report['drift_found']}")
    for row in (report["reference"], *report["candidates"]):
        print(f"{row['label']}: {row.get('node', '?')} / {row['schema']} [{row['outcome']}]")
        if "error" in row:
            print(f"  {row['error']}")
        for change in row.get("changes", []):
            fields = ", ".join(change.get("fields", []))
            suffix = f" ({fields})" if fields else ""
            print(f"  {change['area']}.{change['name']}: {change['kind']}{suffix}")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(64, f"{self.prog}: error: {message}\n")


def main(argv=None):
    parser = Parser(description=__doc__)
    parser.add_argument("--reference", type=target_arg, required=True, metavar="LABEL=SERVICE:SCHEMA")
    parser.add_argument("--candidate", type=target_arg, action="append", required=True,
                        metavar="LABEL=SERVICE:SCHEMA")
    parser.add_argument("--table", type=identifier, required=True)
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--psql", default=os.environ.get("OTB_PSQL", "psql"))
    parser.add_argument("--timeout", type=int, default=10, help="psql process limit in seconds (1–60)")
    args = parser.parse_args(argv)
    targets = [args.reference, *args.candidate]
    if len({target.label for target in targets}) != len(targets):
        parser.error("each label must be unique")
    if len({(target.service, target.schema) for target in targets}) != len(targets):
        parser.error("each service and schema pair must be unique")
    if not 1 <= args.timeout <= 60:
        parser.error("timeout must be between 1 and 60 seconds")

    report = verify(args.reference, args.candidate, args.table, args.psql, args.timeout)
    if args.format == "text":
        show_text(report)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_CODES[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
