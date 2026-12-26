"""Fresh-process compatibility regressions against the already authorized CFFI."""
import datetime
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess

from .runner import execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", dest="selected")
    parser.add_argument("--output", type=pathlib.Path)
    args = parser.parse_args()
    project = pathlib.Path(__file__).resolve().parent.parent
    root = project / "benchmarks"
    output = args.output or project / "conformance/results/legacy-cffi"
    if (output / "receipt.json").exists():
        raise RuntimeError("Preserve existing results; select a new output directory")
    output.mkdir(parents=True, exist_ok=True)
    authorized = json.loads((root / "lisp-benchmark.json").read_text())["authorized_dependencies"]
    for name, revision in authorized.items():
        actual = subprocess.check_output(["git", "-C", str(root / "vendor" / name),
                                          "rev-parse", "HEAD"], text=True).strip()
        if actual != revision:
            raise RuntimeError("Unauthorized dependency revision: " + name)
    # Environment values stay private to the child; never print inherited secrets.
    values = {
        "SBCL_HOME": str(root / "debian/root/usr/lib/sbcl"),
        "PATH": str(root / "bin") + ":" + os.environ["PATH"],
        "XDG_CACHE_HOME": str(root / "cache"),
        "PY4C_DEBIAN_SOURCES": str(root / "debian/root/usr/share/common-lisp"),
        "PY4C_VENDOR": str(root / "vendor"), "PY4C_UPSTREAM": str(root / "upstream-build"),
        "PY4C_PYTHON_INCLUDE": "-I" + str(root / "python-dev/root/usr/include/python3.9"),
        "PY4C_PYTHON_LIB": str(root / "python-dev/root/usr/lib64"),
        "PYTHONPATH": str(root / "extra-root/usr/lib64/python3.9/site-packages"),
        "OPENBLAS_NUM_THREADS": "1",
    }
    os.environ.update(values)
    source = project / "conformance/legacy_cffi.lisp"
    names = re.findall(r'\(check "([^"]+)"', source.read_text())
    assert len(names) == len(set(names)) and names
    if args.selected:
        if set(args.selected) - set(names):
            parser.error("Unknown selected case")
        names = [name for name in names if name in args.selected]
    (output / "source.lisp").write_bytes(source.read_bytes())
    receipt = {"kind": "actual-upstream-compatibility", "results": [],
               "authorized_dependencies": authorized,
               "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
               "upstream_revision": subprocess.check_output(["git", "-C",
                   str(root / "upstream-build"), "rev-parse", "HEAD"], text=True).strip(),
               "limitations": ["Not a new endpoint adapter or full upstream CLUnit suite",
                               "Failure remains a failure; no xfail masking",
                               "Timeout is UNKNOWN and is not automatically replayed"]}
    command = [str(root / "debian/root/usr/bin/sbcl"), "--dynamic-space-size", "1024",
               "--no-sysinit", "--no-userinit", "--disable-debugger", "--script", str(source)]
    for index, name in enumerate(names, 1):
        os.environ["PY4C_CASE"] = name
        execution = execute(command, {}, 20)
        log = output / (name + ".log")
        log.write_text(execution["stdout"] + execution["stderr"])
        if execution["status"] == "UNKNOWN":
            status = "UNKNOWN"
        elif (execution["status"] == "RETURNED" and not execution["encoding_error"]
              and execution["exit_code"] == 0 and "CONFORMANCE PASS " + name in execution["stdout"]):
            status = "PASS"
        else:
            status = "FAIL"
        receipt["results"].append({"case": name, "status": status,
                                   "exit_code": execution["exit_code"], "log": str(log)})
        (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(index, len(names), name, status, flush=True)
    receipt["completed_at"] = datetime.datetime.now(datetime.timezone(
        datetime.timedelta(hours=-6))).isoformat()
    receipt["counts"] = {s: sum(r["status"] == s for r in receipt["results"])
                         for s in ["PASS", "FAIL", "UNKNOWN"]}
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt["counts"]), flush=True)
    return 1 if receipt["counts"]["FAIL"] or receipt["counts"]["UNKNOWN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
