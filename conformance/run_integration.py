"""Execute only the explicitly scoped Python integration subset."""
import argparse
import datetime
import hashlib
import json
import pathlib
import shutil
import sys
from .integration_runner import main as run, profiles, selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    root = pathlib.Path(__file__).resolve().parent.parent
    paths = list((root / "py4c_components").glob("*.py")) + list((root / "conformance").glob("*integration*.py"))
    sources = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    for path in paths:
        destination = args.output / "sources" / path.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    reports = {}
    for name in profiles:
        path = args.output / (name + ".json")
        code = run(["--profile", name, "--report", str(path), "--adapter", sys.executable, "-m", "conformance.integration_subject"])
        reports[name] = {"exit_code": code, "counts": json.loads(path.read_text())["counts"]}
    assert sources == {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    receipt = {"observed_at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-6))).isoformat(),
        "timezone": "UTC-6", "kind": "initial Python integration subset", "selected_cases": len(selected),
        "profiles": reports, "full_core_claimed": False, "CL_Node_SHM_executed": False, "source_sha256": sources}
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return int(any(r["exit_code"] for r in reports.values()))


if __name__ == "__main__":
    raise SystemExit(main())
