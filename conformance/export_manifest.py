import collections
import hashlib
import json
import pathlib

from .catalog import cases, profiles


def main():
    root = pathlib.Path(__file__).resolve().parent
    checks = sum(len(c["checks"]) for c in cases)
    manifest = {"protocol": "py4c-conformance-v1", "status": "test-first; production adapters not implemented",
                "case_count": len(cases), "assertion_count": checks,
                "areas": dict(collections.Counter(c["area"] for c in cases)),
                "profiles": profiles, "cases": cases,
                "source_sha256": {n: hashlib.sha256((root / n).read_bytes()).hexdigest()
                                  for n in ["catalog.py", "hostile_catalog.py", "runner.py", "test_harness.py", "test_hostile.py"]}}
    (root / "CONTRACT-MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"cases": len(cases), "assertions": checks, "profiles": len(profiles)}))


if __name__ == "__main__":
    main()
