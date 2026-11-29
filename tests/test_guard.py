import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "otb-ddl-guard" / "scripts" / "otb_ddl_guard.py"
spec = importlib.util.spec_from_file_location("otb_ddl_guard", SCRIPT)
guard = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = guard
spec.loader.exec_module(guard)


def table(column_type="bigint", with_index=True):
    return {"relation": {"table": {"kind": "r"}}, "columns": {"amount": {"type": column_type}},
            "constraints": {"orders_pkey": {"type": "p"}},
            "indexes": {"ix_order": {"valid": True}} if with_index else {}}


def payload(definition):
    return {"node": "labdn1", "database": "postgres", "table": definition}


class GuardTests(unittest.TestCase):
    ref = guard.Target("CN", "cn", "expected")
    candidate = guard.Target("DN", "dn", "candidate")
    unavailable = guard.Target("OFFLINE", "off", "candidate")

    def report(self, responses, include_offline=False):
        def fetch(target, *_):
            result = responses[target.label]
            if isinstance(result, Exception):
                raise result
            return result
        candidates = [self.candidate]
        if include_offline:
            candidates.append(self.unavailable)
        return guard.verify(self.ref, candidates, "orders", "psql", 1, fetch)

    def test_identical_definitions_have_no_changes(self):
        report = self.report({"CN": payload(table()), "DN": payload(table())})
        self.assertEqual(report["status"], "same")
        self.assertFalse(report["drift_found"])
        self.assertEqual(report["candidates"][0]["changes"], [])

    def test_type_and_missing_index_are_reported_separately(self):
        self.assertEqual(guard.compare(table(), table("integer", False)), [
            {"area": "columns", "name": "amount", "kind": "changed", "fields": ["type"]},
            {"area": "indexes", "name": "ix_order", "kind": "missing"}])

    def test_index_validity_change(self):
        target = table()
        target["indexes"]["ix_order"]["valid"] = False
        self.assertEqual(guard.compare(table(), target)[0]["fields"], ["valid"])

    def test_missing_candidate_table_is_confirmed_drift(self):
        report = self.report({"CN": payload(table()), "DN": payload(None)})
        self.assertEqual(report["status"], "drift")
        self.assertEqual(report["candidates"][0]["changes"], [
            {"area": "relation", "name": "table", "kind": "missing"}])

    def test_missing_reference_cannot_certify_candidates(self):
        report = self.report({"CN": payload(None), "DN": payload(table())})
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["reference"]["error"], "reference_table_missing")
        self.assertEqual(report["candidates"][0]["outcome"], "not_compared")

    def test_unavailable_node_does_not_hide_confirmed_drift(self):
        report = self.report({"CN": payload(table()), "DN": payload(table("integer")),
                              "OFFLINE": guard.CatalogError("timeout")}, True)
        self.assertEqual(report["status"], "incomplete")
        self.assertTrue(report["drift_found"])
        self.assertEqual(report["candidates"][1]["outcome"], "unavailable")

    def test_catalog_requires_open_ten_base_identity(self):
        with self.assertRaises(guard.CatalogError):
            guard.decode_catalog('{"node": null, "database": "postgres", "table": null}')

    def test_target_validates_service_and_control_characters(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            guard.target_arg("DN=x;cmd:db")
        with self.assertRaises(argparse.ArgumentTypeError):
            guard.identifier("a\nb")

    def test_subprocess_uses_one_service_and_literal_variables(self):
        completed = subprocess.CompletedProcess([], 0, json.dumps(payload(table())), "")
        with mock.patch.object(guard.subprocess, "run", return_value=completed) as invoke:
            with mock.patch.dict(guard.os.environ, {"PGHOST": "ambient-host"}):
                guard.read_catalog(guard.Target("DN", "good", "a'b"), 'odd "name"', "psql", 10)
        args, kwargs = invoke.call_args
        self.assertIn("schema=a'b", args[0])
        self.assertIn('table=odd "name"', args[0])
        self.assertNotIn("PGHOST", kwargs["env"])
        self.assertEqual(kwargs["env"]["PGSERVICE"], "good")

    def test_native_errors_are_reported_by_category_only(self):
        result = subprocess.CompletedProcess([], 3, "", "sensitive raw psql error")
        with mock.patch.object(guard.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(guard.CatalogError, "^catalog_query_failed$"):
                guard.read_catalog(self.ref, "orders", "psql", 10)

    def test_psql_process_timeout(self):
        with mock.patch.object(guard.subprocess, "run", side_effect=subprocess.TimeoutExpired("psql", 1)):
            with self.assertRaisesRegex(guard.CatalogError, "^timeout$"):
                guard.read_catalog(self.ref, "orders", "psql", 1)

    def test_cli_invalid_arguments_have_distinct_exit_code(self):
        result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 64)
        self.assertIn("--reference", result.stderr)


if __name__ == "__main__":
    unittest.main()
