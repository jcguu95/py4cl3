"""Verify hostile-test construction and controller behavior, not production."""
import itertools
import pathlib
import sys
import tempfile
import unittest

from .catalog import cases, profiles
from .component_catalog import cases as component_cases, profiles as component_profiles
from .runner import ContractFailure, execute, validate
from .test_harness import oracle_witness


class HostileTests(unittest.TestCase):
    def test_long_or_runtime_specific_work_is_explicitly_selected(self):
        soak = next(c for c in cases if "one-hour" in c["id"])
        self.assertEqual([name for name, p in profiles.items()
                          if set(soak["requires"]) <= set(p["capabilities"])], ["soak"])
        relocation = next(c for c in cases if "actual-storage-relocation" in c["id"])
        self.assertEqual([name for name, p in profiles.items()
                          if set(relocation["requires"]) <= set(p["capabilities"])], ["relocation"])
        self.assertEqual([name for name, p in component_profiles.items()
                          if "relocation-fixture" in p["capabilities"]], ["runtime-adapter-cl-relocation"])
        workload = next(s for s in soak["steps"] if s["op"] == "run_workload")
        self.assertEqual(workload["args"]["duration_seconds"], 3600)
        self.assertFalse(workload["args"]["replay_unknown"])
        self.assertGreater(soak["timeout_seconds"], workload["args"]["duration_seconds"])

    def test_ownership_schedule_covers_all_orders_and_correct_root_states(self):
        selected = [c for c in component_cases if c["id"].startswith("ownership/interleave-")]
        self.assertEqual(len(selected), 6)
        orders = set()
        for case in selected:
            remaining = 3
            events = []
            for step in case["steps"]:
                if step["op"] in ["release_acquisition", "unpin_call"]:
                    remaining -= 1
                    events.append(step["args"].get("token", "unpin"))
                if step["op"] == "observe" and step["args"]["field"] == "root_needed":
                    check = next(k for k in case["checks"] if k["step"] == step["id"] and k["path"] == ["data", "value"])
                    self.assertIs(check["expected"], remaining > 0)
            orders.add(tuple(events))
        self.assertEqual(orders, set(itertools.permutations(["a", "b", "unpin"])))

    def test_codec_generated_defects_preserve_valid_control(self):
        selected = [c for c in component_cases if c["id"].startswith("codec/generated-")]
        self.assertEqual(len(selected), 24)
        signatures = set()
        for case in selected:
            steps = case["steps"]
            mutation = next(s for s in steps if s["op"] == "mutate_encoded_fixture")
            signatures.add((mutation["args"]["seed"], mutation["args"]["defect"]))
            self.assertTrue(mutation["args"]["retain_bytes"])
            decodes = [s for s in steps if s["op"] == "decode"]
            self.assertEqual([s["args"]["frame"] for s in decodes], ["bad", "valid"])
            statuses = [next(k["expected"] for k in case["checks"]
                             if k["step"] == s["id"] and k["path"] == ["status"]) for s in decodes]
            self.assertEqual(statuses, ["error", "ok"])
        self.assertEqual(len(signatures), 24)

    def test_gc_requires_physical_evidence_not_just_gc_count(self):
        for corpus in [cases, component_cases]:
            selected = [c for c in corpus if "relocation" in c["id"]]
            self.assertTrue(selected)
            for case in selected:
                self.assertTrue(any(k["path"] == ["data", "value"] and k["expected"] is True and
                    next(s for s in case["steps"] if s["id"] == k["step"])["args"].get("field") ==
                    "physical_relocation_or_reuse_observed" for k in case["checks"]))

    def test_nonnegative_bounded_metrics_reject_bad_numbers(self):
        case = next(c for c in cases if c["id"].startswith("stress-schedules/"))
        check = next(k for k in case["checks"] if k["operator"] == "at-most")
        for bad in [-1, True, float("nan"), float("inf"), 10**1000, check["expected"] + 1]:
            response = oracle_witness(case)
            row = next(r for r in response["observations"] if r["step"] == check["step"])
            row["data"][check["path"][-1]] = bad
            with self.subTest(value=repr(bad)[:40]), self.assertRaises(ContractFailure):
                validate(case, response, production=False)

    def test_combined_stdout_stderr_cap(self):
        result = execute([sys.executable, "-c", "import os; os.write(1,b'x'*700); os.write(2,b'y'*700)"],
                         {}, 2, output_limit=1024)
        self.assertEqual(result["status"], "OUTPUT_LIMIT")
        self.assertLessEqual(len(result["stdout"]) + len(result["stderr"]), 1024)

    def test_partial_utf8_reads_are_decoded_after_collection(self):
        result = execute([sys.executable, "-c",
            "import os; data='繁體🙂'.encode(); [os.write(1,bytes([b])) for b in data]"], {}, 2)
        self.assertEqual(result["stdout"], "繁體🙂")
        self.assertFalse(result["encoding_error"])

    def test_timeout_after_effect_preserves_unknown_and_does_not_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = pathlib.Path(directory) / "effects"
            script = ("import sys,threading; "
                      "f=open(sys.argv[1],'a'); f.write('effect\\n'); f.flush(); "
                      "threading.Event().wait()")
            result = execute([sys.executable, "-c", script, str(ledger)], {}, 1)
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertEqual(ledger.read_text(), "effect\n")
            self.assertIn("no replay", result["reason"])

    def test_exited_child_with_inherited_pipes_is_bounded(self):
        # fork child stays in the runner-created process group; no shared runtime.
        script = "import os,threading; pid=os.fork(); os._exit(0) if pid else threading.Event().wait()"
        result = execute([sys.executable, "-c", script], {}, 0.3)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIn("deadline", result["reason"])


if __name__ == "__main__":
    unittest.main()
