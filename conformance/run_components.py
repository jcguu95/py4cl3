"""Only isolated subjects. Never launches integration or a multi-runtime mesh."""
import argparse
import datetime
import hashlib
import json
import pathlib
import shutil
import sys
from .components import main as run

PROFILES = ["contract", "endpoint", "ownership", "buffers", "codec", "transport-socket",
            "runtime-adapter-python", "gc-policy"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    root = pathlib.Path(__file__).resolve().parent.parent
    sources = list((root / "py4c_components").glob("*.py")) + [root / "conformance/component_subject.py"]
    checksums = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    for path in sources:
        destination = args.output / "sources" / path.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    results = {}
    for profile in PROFILES:
        path = args.output / (profile + ".json")
        code = run(["--profile", profile, "--report", str(path), "--adapter", sys.executable,
                    "-m", "conformance.component_subject"])
        results[profile] = {"exit_code": code, "counts": json.loads(path.read_text())["counts"]}
    assert checksums == {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    receipt = {"kind": "isolated real component implementations with injected interface doubles",
               "observed_at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-6))).isoformat(),
               "timezone": "UTC-6",
               "integration_executed": False, "Rust": False, "results": results,
               "source_sha256": checksums}
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return int(any(r["exit_code"] != 0 for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
