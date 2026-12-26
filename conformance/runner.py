"""Run the same black-box assertions against any explicitly selected adapter."""
import argparse
import datetime
import json
import math
import os
import pathlib
import selectors
import signal
import subprocess
import sys
import time

from .catalog import cases, profiles


class ContractFailure(AssertionError):
    pass


def strict_equal(actual, expected):
    # Python's True == 1 must never hide a type conversion error.
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            strict_equal(actual[k], expected[k]) for k in expected)
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(
            strict_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def lookup(value, path):
    for component in path:
        try:
            value = value[component]
        except (KeyError, IndexError, TypeError) as error:
            raise ContractFailure("Missing observation path: " + repr(path)) from error
    return value


def validate(case, response, *, production=True):
    if not isinstance(response, dict) or response.get("completed") is not True:
        raise ContractFailure("Adapter did not confirm completion")
    provenance = response.get("provenance")
    if production and (not isinstance(provenance, dict) or provenance.get("kind") != "production"):
        raise ContractFailure("Fixture/model results are not production conformance")
    rows = response.get("observations")
    if not isinstance(rows, list):
        raise ContractFailure("Missing observations")
    expected_ids = [s["id"] for s in case["steps"]]
    observed_ids = [r.get("step") for r in rows if isinstance(r, dict)]
    if (len(observed_ids) != len(rows) or any(type(s) is not str for s in observed_ids)
            or sorted(observed_ids) != sorted(expected_ids)):
        raise ContractFailure("Missing, duplicate, or unexpected step observations")
    by_id = {r["step"]: r for r in rows}
    for check in case["checks"]:
        value = lookup(by_id[check["step"]], check["path"])
        operator = check["operator"]
        expected = check["expected"]
        if operator == "equal":
            valid = strict_equal(value, expected)
        elif operator == "at-most":
            valid = (type(value) in (int, float) and
                     (type(value) is int or math.isfinite(value)) and 0 <= value <= expected)
        elif operator == "edges-allowed":
            valid = isinstance(value, list) and all(
                isinstance(edge, list) and len(edge) == 2 and edge in expected for edge in value)
        elif operator == "edges-required":
            valid = isinstance(value, list) and all(edge in value for edge in expected)
        else:
            raise ContractFailure("Unknown assertion operator " + operator)
        if not valid:
            raise ContractFailure(f"{check['step']} {check['path']}: expected {expected!r}, got {value!r}")


def execute(command, payload, timeout, output_limit=4194304):
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True)
    selector = selectors.DefaultSelector()
    pending = json.dumps(payload, allow_nan=False).encode()
    streams = {"stdout": bytearray(), "stderr": bytearray()}
    selector.register(process.stdout, selectors.EVENT_READ, "stdout")
    selector.register(process.stderr, selectors.EVENT_READ, "stderr")
    os.set_blocking(process.stdin.fileno(), False)
    selector.register(process.stdin, selectors.EVENT_WRITE, "stdin")
    deadline = time.monotonic() + timeout
    status, reason = "RETURNED", ""
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                status, reason = "UNKNOWN", "case deadline exceeded; no replay"
                break
            for key, _ in selector.select(remaining):
                if key.data == "stdin":
                    try:
                        sent = os.write(key.fileobj.fileno(), pending)
                        pending = pending[sent:]
                    except BrokenPipeError:
                        pending = b""
                    except BlockingIOError:
                        continue
                    if not pending:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                else:
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                    else:
                        available = output_limit - sum(len(s) for s in streams.values())
                        streams[key.data].extend(chunk[:available])
                        if len(chunk) > available:
                            status, reason = "OUTPUT_LIMIT", "adapter output limit exceeded"
                            break
            if status != "RETURNED":
                break
        if status == "RETURNED":
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                status, reason = "UNKNOWN", "case deadline exceeded; no replay"
        if status != "RETURNED":
            # Only this runner's newly created case group, never shared runtimes.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                status, reason = "UNKNOWN", "termination not confirmed; preserve case without replay"
    finally:
        selector.close()
        for stream in [process.stdin, process.stdout, process.stderr]:
            if not stream.closed:
                stream.close()
    encoding_error = False
    decoded = {}
    for name, data in streams.items():
        try:
            decoded[name] = data.decode("utf-8")
        except UnicodeDecodeError:
            encoding_error = True
            decoded[name] = data.decode("utf-8", errors="replace")
    return {"status": status, "reason": reason, **decoded,
            "encoding_error": encoding_error, "exit_code": process.returncode}


def payload_for(case, profile):
    # The adapter gets commands, never expected results or assertion expressions.
    return {"protocol": "py4c-conformance-v1", "case_id": case["id"],
            "configuration": profile, "steps": case["steps"]}


def reject_nonfinite(token):
    raise ValueError("Non-finite JSON token: " + token)


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key: " + key)
        result[key] = value
    return result


def main(argv=None, *, catalog_cases=None, profile_map=None, validator=validate,
         catalog_filter=None, configuration_validator=None,
         protocol="py4c-conformance-v1", kind="production-conformance"):
    available_cases = cases if catalog_cases is None else catalog_cases
    available_profiles = profiles if profile_map is None else profile_map
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(available_profiles),
                        default="embedded" if profile_map is None else next(iter(available_profiles)))
    parser.add_argument("--case", help="case ID prefix")
    parser.add_argument("--report", type=pathlib.Path, required=True)
    parser.add_argument("--plan", action="store_true", help="list pending cases without execution")
    parser.add_argument("--adapter", nargs=argparse.REMAINDER,
                        help="explicitly authorized adapter executable and arguments")
    args = parser.parse_args(argv)
    configuration = available_profiles[args.profile]
    selected = [c for c in available_cases if (not args.case or c["id"].startswith(args.case))
                and (catalog_filter is None or catalog_filter(c, configuration))]
    if not selected:
        parser.error("No matching cases")
    report = {"profile": args.profile, "kind": "plan" if args.plan else kind,
              "observed_at": datetime.datetime.now(datetime.timezone(
                  datetime.timedelta(hours=-6))).isoformat(), "results": []}
    failures = pending = 0
    for case in selected:
        row = {"case": case["id"], "area": case["area"]}
        missing = sorted(set(case["requires"]) - set(configuration["capabilities"]))
        if missing:
            row.update(status="NOT_APPLICABLE", missing_capabilities=missing)
        elif args.plan or not args.adapter:
            row.update(status="PENDING", reason="No implementation adapter executed")
            pending += 1
        else:
            payload = payload_for(case, configuration)
            payload["protocol"] = protocol
            execution = execute(args.adapter, payload, case["timeout_seconds"])
            row["execution"] = execution
            if execution["status"] == "UNKNOWN":
                row["status"] = "UNKNOWN"
                failures += 1
            else:
                try:
                    if execution["exit_code"]:
                        raise ContractFailure("Adapter process failed")
                    if execution["status"] != "RETURNED" or execution["encoding_error"]:
                        raise ContractFailure(execution["reason"] or "Invalid UTF-8 output")
                    response = json.loads(execution["stdout"], parse_constant=reject_nonfinite,
                                          object_pairs_hook=reject_duplicate_keys)
                    if configuration_validator is None:
                        validator(case, response)
                    else:
                        configuration_validator(case, response, configuration)
                    row["status"] = "PASS"
                except (AssertionError, ValueError, TypeError) as error:
                    row.update(status="FAIL", reason=str(error))
                    failures += 1
        report["results"].append(row)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.report.with_suffix(".tmp.json")
        temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        temporary.replace(args.report)
    report["counts"] = {status: sum(r["status"] == status for r in report["results"])
                        for status in ["PASS", "FAIL", "UNKNOWN", "PENDING", "NOT_APPLICABLE"]}
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["counts"]))
    return 1 if failures else 2 if pending and not args.plan else 0


if __name__ == "__main__":
    sys.exit(main())
