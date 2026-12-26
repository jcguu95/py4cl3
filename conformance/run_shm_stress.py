"""Actual checked SHM stress + hostile inputs against the instrumented prototype."""
import datetime
import hashlib
import json
import os
import pathlib
import subprocess
import time

from .runner import execute


def main():
    project = pathlib.Path(__file__).resolve().parent.parent
    root = project / "conformance"
    output = root / "results/shm-stress"
    if (output / "receipt.json").exists():
        raise RuntimeError("Preserve existing stress results; no automatic replay")
    output.mkdir(parents=True, exist_ok=True)
    binary = root / "shm-stress"
    sanitized = root / "shm-stress-sanitized"
    common = ["/usr/bin/gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
              str(root / "shm_stress.c"), "-pthread", "-L/usr/lib64",
              "-Wl,-rpath,/usr/lib64", "-l:libpython3.9.so.1.0"]
    normal_build = common + ["-O2", "-o", str(binary)]
    subprocess.run(normal_build, check=True, timeout=30)
    libraries = project / "benchmarks/extra-root/usr/lib64"
    sanitizer_build = common + ["-O1", "-g", "-fsanitize=address,undefined",
        "-fno-omit-frame-pointer", "-L" + str(libraries), "-Wl,-rpath," + str(libraries),
        "-o", str(sanitized)]
    subprocess.run(sanitizer_build, check=True, timeout=30)
    cpus = sorted(os.sched_getaffinity(0))
    assert len(cpus) >= 8
    receipt = {"kind": "instrumented-existing-shm-prototype", "results": [], "parallel": [],
        "builds": [normal_build, sanitizer_build], "cpus": cpus[:8],
        "sources": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                    [root / "shm_stress.c", root / "stress-transport.c", root / "stress-thorough.c",
                     root / "run_shm_stress.py"]},
        "instrumentation": "Only the Python increment fixture gains an execution counter; transport and validation logic copied unchanged",
        "limitations": ["One fixed slot per connection; independent parallel pairs, not a shared MPSC queue",
            "No GC/epoch/offset descriptors or full endpoint protocol in this prototype",
            "Hostile tests publish malformed headers under the protocol; arbitrary concurrent malicious shared writes are outside its guarantee",
            "CPython is not sanitizer-instrumented; leak checks disabled; no race proof",
            "Wall time here is stress bookkeeping, not isolated performance benchmarking"]}

    def save():
        (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")

    def run(mode, kind, count, instrumented=False):
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0:abort_on_error=1"
        os.environ["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
        command = [str(sanitized if instrumented else binary), mode, kind, str(count),
                   str(cpus[0]), str(cpus[1])]
        begin = time.monotonic()
        execution = execute(command, {}, 45)
        log = output / f"{mode}-{kind}-{count}-{'san' if instrumented else 'normal'}.log"
        log.write_text(execution["stdout"] + execution["stderr"])
        row = {"mode": mode, "kind": kind, "input": count, "sanitized": instrumented,
               "elapsed_seconds": time.monotonic() - begin, "log": str(log),
               "exit_code": execution["exit_code"]}
        if execution["status"] == "UNKNOWN":
            row["status"] = "UNKNOWN"
        elif execution["status"] != "RETURNED" or execution["encoding_error"]:
            row["status"] = "FAIL"
        else:
            try:
                observed = json.loads(execution["stdout"])
                row["observed"] = observed
                row["status"] = observed["status"]
                expected_code = 0 if row["status"] == "PASS" else 1
                if execution["exit_code"] != expected_code:
                    row["status"] = "FAIL"
                if any(s in execution["stderr"] for s in ["AddressSanitizer", "runtime error:"]):
                    row["status"] = "FAIL"
                if kind in ["opcode", "oversize", "batch-overflow"]:
                    if "invalid request bounds/opcode" not in execution["stderr"]:
                        row["status"] = "FAIL"
                elif execution["stderr"]:
                    row["status"] = "FAIL"
            except (KeyError, ValueError):
                row["status"] = "FAIL"
        receipt["results"].append(row)
        save()
        print(mode, kind, count, "san" if instrumented else "normal", row["status"], flush=True)

    modes = ["shm-sem", "shm-spin", "shm-hybrid"]
    for mode in modes:
        run(mode, "volume", 1000000)
        run(mode, "duplicate", 0)
        for count in range(12):
            run(mode, "opcode", count)
        for count in [0, 1, 4096, 1048576]:
            run(mode, "oversize", count)
        run(mode, "batch-overflow", 0)
        run(mode, "volume", 20000, True)
        run(mode, "oversize", 0, True)
        run(mode, "batch-overflow", 0, True)
    for mode in modes:
        processes = []
        for pair in range(4):
            log = output / (mode + "-parallel-" + str(pair) + ".log")
            stream = log.open("w")
            command = [str(binary), mode, "volume", "500000", str(cpus[2*pair]), str(cpus[2*pair+1])]
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            processes.append((process, stream, log, command))
        group = {"mode": mode, "pairs": []}
        for process, stream, log, command in processes:
            try:
                code = process.wait(timeout=45)
                status = "PASS" if code == 0 else "FAIL"
            except subprocess.TimeoutExpired:
                import signal
                os.killpg(process.pid, signal.SIGKILL)
                code = process.wait()
                status = "UNKNOWN"
            stream.close()
            try:
                observed = json.loads(log.read_text())
                if observed["status"] != "PASS" or observed["requests"] != 500000:
                    status = "FAIL"
            except (KeyError, ValueError):
                observed = None
                if status != "UNKNOWN": status = "FAIL"
            group["pairs"].append({"command": command, "status": status, "exit_code": code,
                                    "observed": observed, "log": str(log)})
        receipt["parallel"].append(group)
        save()
        print(mode, "parallel", [p["status"] for p in group["pairs"]], flush=True)
    all_rows = receipt["results"] + [p for g in receipt["parallel"] for p in g["pairs"]]
    receipt["counts"] = {s: sum(r["status"] == s for r in all_rows) for s in ["PASS", "FAIL", "UNKNOWN"]}
    receipt["completed_at"] = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-6))).isoformat()
    save()
    print(json.dumps(receipt["counts"]), flush=True)
    return 1 if receipt["counts"]["FAIL"] or receipt["counts"]["UNKNOWN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
