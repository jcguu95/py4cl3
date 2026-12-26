"""Self-tests of component isolation assertions, not passes of missing subjects."""
import copy
import json
import pathlib
import tempfile
import unittest

from .component_catalog import DEPENDENCIES, cases, profiles
from .components import main, validate_component
from .runner import ContractFailure, payload_for
from .test_harness import oracle_witness, set_path


def witness(case, production=False):
    response = oracle_witness(case)
    response["provenance"].update(scope="component", subject=case["component"], backend="local")
    if production:
        response["provenance"]["kind"] = "production"
    injected, _ = DEPENDENCIES[case["component"]]
    response.update(loaded_components=[case["component"]], injected_interfaces=copy.deepcopy(injected))
    return response


class ComponentOracleTests(unittest.TestCase):
    def test_all_subjects_have_cases_and_compatible_profiles(self):
        self.assertEqual(set(DEPENDENCIES), {c["component"] for c in cases})
        self.assertEqual(len(cases), len({c["id"] for c in cases}))
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertEqual(case["steps"][0]["op"], "create_component")
                self.assertNotIn("open", [s["op"] for s in case["steps"]])
                self.assertTrue(any(c["component"] == case["component"] and
                    set(case["requires"]) <= set(c["capabilities"]) for c in profiles.values()))
                validate_component(case, witness(case), production=False)

    def test_each_component_assertion_rejects_corruption(self):
        for case in cases:
            for check in case["checks"]:
                with self.subTest(case=case["id"], step=check["step"], path=check["path"]):
                    response = witness(case)
                    row = next(r for r in response["observations"] if r["step"] == check["step"])
                    set_path(row, check["path"], None if check["expected"] is not None else {"corrupt": True})
                    with self.assertRaises(ContractFailure):
                        validate_component(case, response, production=False)

    def test_loading_a_forbidden_component_fails(self):
        for case in cases:
            forbidden = set(DEPENDENCIES) - set(DEPENDENCIES[case["component"]][1])
            for component in forbidden:
                with self.subTest(case=case["id"], imported=component):
                    response = witness(case)
                    response["loaded_components"].append(component)
                    with self.assertRaises(ContractFailure):
                        validate_component(case, response, production=False)

    def test_wrong_scope_subject_backend_or_injection_fails(self):
        case = next(c for c in cases if c["component"] == "ownership")
        config = profiles["ownership"]
        for mutation in ["scope", "subject", "backend", "injection", "missing-subject", "duplicate-load"]:
            response = witness(case)
            if mutation in ["scope", "subject", "backend"]:
                response["provenance"][mutation] = "incorrect"
            elif mutation == "injection":
                response["injected_interfaces"] = {}
            elif mutation == "missing-subject":
                response["loaded_components"] = ["contract"]
            else:
                response["loaded_components"].append("ownership")
            with self.subTest(mutation=mutation), self.assertRaises(ContractFailure):
                validate_component(case, response, config, production=False)

    def test_whole_framework_cannot_pass_as_unit_test(self):
        case = next(c for c in cases if c["component"] == "ownership")
        response = witness(case, production=True)
        response["loaded_components"].append("endpoint")
        with self.assertRaises(ContractFailure):
            validate_component(case, response)

    def test_oracle_fixture_is_never_real_subject_evidence(self):
        with self.assertRaises(ContractFailure):
            validate_component(cases[0], witness(cases[0]))

    def test_no_expected_results_sent_to_component(self):
        for case in cases:
            payload = payload_for(case, next(c for c in profiles.values() if c["component"] == case["component"]))
            self.assertNotIn("checks", payload)
            self.assertNotIn("expected", payload)

    def test_missing_subject_is_pending_and_only_selected_component_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "report.json"
            self.assertEqual(main(["--profile", "ownership", "--report", str(path)]), 2)
            report = json.loads(path.read_text())
            self.assertTrue(report["results"])
            self.assertTrue(all(r["area"] == "ownership" for r in report["results"]))
            self.assertEqual(report["counts"]["PASS"], 0)


if __name__ == "__main__":
    unittest.main()
