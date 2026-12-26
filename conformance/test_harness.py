"""Tests of the test oracle. These are never endpoint conformance passes."""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from .catalog import cases, profiles, reachable
from .runner import (ContractFailure, execute, payload_for, strict_equal, validate,
                     reject_duplicate_keys, reject_nonfinite)


def set_path(row, path, value):
    for key in path[:-1]:
        row = row.setdefault(key, {})
    row[path[-1]] = value


def oracle_witness(case):
    # Build a satisfying trace solely to exercise assertions, never an adapter.
    rows = {s["id"]: {"step": s["id"]} for s in case["steps"]}
    for check in case["checks"]:
        set_path(rows[check["step"]], check["path"], copy.deepcopy(check["expected"]))
    return {"completed": True, "provenance": {"kind": "oracle-fixture"},
            "observations": list(rows.values())}


class OracleTests(unittest.TestCase):
    def test_catalog_structure_and_consistency(self):
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        for case in cases:
            with self.subTest(case=case["id"]):
                ids = [s["id"] for s in case["steps"]]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertGreater(case["timeout_seconds"], 0)
                self.assertTrue(any(set(case["requires"]) <= set(p["capabilities"])
                                    for p in profiles.values()), "Unreachable capability requirements")
                self.assertTrue(all(s in ids for s in [c["step"] for c in case["checks"]]))
                self.assertGreater(len(case["checks"]), len(ids), "No behavioral assertions")
                validate(case, oracle_witness(case), production=False)

    def test_each_assertion_rejects_corruption(self):
        self.mutations = 0
        for case in cases:
            witness = oracle_witness(case)
            for check in case["checks"]:
                with self.subTest(case=case["id"], step=check["step"], path=check["path"]):
                    corrupted = copy.deepcopy(witness)
                    row = next(r for r in corrupted["observations"] if r["step"] == check["step"])
                    wrong = {"corrupted": True} if check["expected"] is None else None
                    set_path(row, check["path"], wrong)
                    with self.assertRaises(ContractFailure):
                        validate(case, corrupted, production=False)
                    self.mutations += 1
        self.assertGreater(self.mutations, 1000)

    def test_missing_duplicate_extra_and_incomplete(self):
        case = cases[0]
        witness = oracle_witness(case)
        for operation in ["missing", "duplicate", "extra", "unfinished", "untyped-step"]:
            bad = copy.deepcopy(witness)
            if operation == "missing":
                bad["observations"].pop()
            elif operation == "duplicate":
                bad["observations"].append(copy.deepcopy(bad["observations"][0]))
            elif operation == "extra":
                bad["observations"].append({"step": "unknown"})
            elif operation == "unfinished":
                bad["completed"] = False
            else:
                bad["observations"][0]["step"] = 0
            with self.subTest(operation=operation), self.assertRaises(ContractFailure):
                validate(case, bad, production=False)

    def test_fixture_is_not_production_evidence(self):
        with self.assertRaises(ContractFailure):
            validate(cases[0], oracle_witness(cases[0]))

    def test_strict_types_and_nesting(self):
        self.assertFalse(strict_equal(True, 1))
        self.assertFalse(strict_equal(1, 1.0))
        self.assertFalse(strict_equal({"value": False}, {"value": 0}))
        self.assertFalse(strict_equal([1, True], [1, 1]))
        self.assertTrue(strict_equal({"x": [True, 1]}, {"x": [True, 1]}))

    def test_payload_contains_no_oracle(self):
        for case in cases:
            payload = payload_for(case, profiles["embedded"])
            self.assertNotIn("checks", payload)
            self.assertNotIn("expected", payload)
            self.assertEqual(payload["steps"], case["steps"])

    def test_independent_gc_oracle(self):
        self.assertEqual(reachable([0, 1, 2], [(0, 1), (1, 0)], []), [])
        self.assertEqual(reachable([0, 1, 2], [(0, 1), (1, 0)], [0]), [0, 1])
        self.assertEqual(reachable([0, 1, 2], [(0, 1), (1, 2)], [0]), [0, 1, 2])

    def test_forbidden_module_coupling_is_rejected(self):
        case = next(c for c in cases if c["id"] == "modularity/dependency-graph")
        witness = oracle_witness(case)
        row = next(r for r in witness["observations"] if "imports" in r.get("data", {}))
        for edge in [["transport", "runtime-adapter"], ["codec", "transport"],
                     ["runtime-adapter", "codec"], ["ownership", "transport"],
                     ["buffers", "runtime-adapter"], ["unknown-module", "endpoint"]]:
            bad = copy.deepcopy(witness)
            changed = next(r for r in bad["observations"] if r["step"] == row["step"])
            changed["data"]["imports"].append(edge)
            with self.subTest(edge=edge), self.assertRaises(ContractFailure):
                validate(case, bad, production=False)

    def test_child_deadline_is_unknown_not_retry(self):
        result = execute([sys.executable, "-c", "import threading; threading.Event().wait()"], {}, 0.1)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertLess(result["exit_code"], 0)

    def test_hostile_output_is_bounded(self):
        result = execute([sys.executable, "-c", "print('x'*1000000)"], {}, 2, output_limit=1024)
        self.assertEqual(result["status"], "OUTPUT_LIMIT")
        self.assertLessEqual(len(result["stdout"]) + len(result["stderr"]), 1024)

    def test_large_input_does_not_deadlock_pipes(self):
        payload = {"data": "x" * 1048576}
        result = execute([sys.executable, "-c",
            "import json,sys; print(len(json.load(sys.stdin)['data']))"], payload, 2)
        self.assertEqual(result["status"], "RETURNED")
        self.assertEqual(result["stdout"].strip(), "1048576")

    def test_duplicate_keys_nonfinite_and_invalid_utf8(self):
        with self.assertRaises(ValueError):
            json.loads('{"completed":false,"completed":true}', object_pairs_hook=reject_duplicate_keys)
        with self.assertRaises(ValueError):
            json.loads('{"value":NaN}', parse_constant=reject_nonfinite)
        result = execute([sys.executable, "-c", "import sys;sys.stdout.buffer.write(bytes([255]))"], {}, 2)
        self.assertTrue(result["encoding_error"])

    def test_missing_adapter_is_pending_and_nonzero(self):
        with tempfile.TemporaryDirectory() as directory:
            report = pathlib.Path(directory) / "report.json"
            completed = subprocess.run([sys.executable, "-m", "conformance.runner",
                "--case", "values/false", "--report", str(report)], capture_output=True, text=True)
            self.assertEqual(completed.returncode, 2)
            result = json.loads(report.read_text())
            self.assertEqual(result["counts"]["PENDING"], 1)
            self.assertEqual(result["counts"]["PASS"], 0)

    def test_zero_exit_without_results_is_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            report = pathlib.Path(directory) / "report.json"
            completed = subprocess.run([sys.executable, "-m", "conformance.runner",
                "--case", "values/false", "--report", str(report), "--adapter", sys.executable,
                "-c", "import json; print(json.dumps({'completed':True,'provenance':{'kind':'production'},'observations':[]}))"],
                capture_output=True, text=True)
            self.assertEqual(completed.returncode, 1)
            self.assertEqual(json.loads(report.read_text())["counts"]["FAIL"], 1)


if __name__ == "__main__":
    unittest.main()
