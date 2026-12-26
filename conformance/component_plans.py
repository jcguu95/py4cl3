import argparse
import collections
import hashlib
import json
import pathlib

from .component_catalog import DEPENDENCIES, cases, profiles
from .components import main as run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path)
    args = parser.parse_args()
    root = pathlib.Path(__file__).resolve().parent
    manifest = {"protocol": "py4c-component-v1", "status": "test corpus; real-subject availability and results are recorded separately",
                "case_count": len(cases), "assertion_count": sum(len(c["checks"]) for c in cases),
                "components": dict(collections.Counter(c["component"] for c in cases)),
                "dependencies": DEPENDENCIES, "profiles": profiles, "cases": cases,
                "source_sha256": {n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in
                                  ["catalog.py", "component_catalog.py", "hostile_catalog.py", "components.py", "runner.py", "test_components.py", "test_hostile.py"]}}
    (root / "COMPONENT-MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    plans = args.output or root / "results/components-v1/plans"
    plans.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in profiles:
        path = plans / (name + ".json")
        assert run(["--profile", name, "--plan", "--report", str(path)]) == 0
        result = json.loads(path.read_text())
        assert result["counts"]["PASS"] == 0 and result["counts"]["FAIL"] == 0
        assert all(r["area"] == profiles[name]["component"] for r in result["results"])
        summary[name] = result["counts"]
    (plans / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"{len(cases)} independent scenarios, {manifest['assertion_count']} assertions, "
          f"{len(profiles)} profiles; no production component passes")


if __name__ == "__main__":
    main()
