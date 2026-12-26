"""Real integration fixture driver; no imports of scenarios or expected checks."""
import hashlib
import json
import os
import sys
from py4c_components.contract import ComponentError, require
from .integration_fixtures import create_pair


def main():
    payload = json.load(sys.stdin)
    require(payload["protocol"] == "py4c-conformance-v1", "InvalidProtocol")
    configuration = payload["configuration"]
    mode = "direct" if configuration["transport"] == "direct" else "socket"
    pair = None
    observations = []
    peer_info = None
    try:
        for step in payload["steps"]:
            operation, args = step["op"], step["args"]
            try:
                if operation == "open":
                    require(args["limits"] == {"queue_capacity": 2, "frame_bytes": 4096, "decoded_bytes": 8192, "nested_depth": 8},
                            "UnsupportedConfiguration")
                    pair = create_pair(mode)
                    data = {}
                elif operation == "call":
                    data = {"result": pair.client.call(args["target"], args["arguments"])}
                elif operation == "observe":
                    require(args["subject"] == "fixtures" and args["field"] == "evaluation_side_effects", "UnsupportedObservation")
                    data = {"value": pair.client.fixture_state["evaluation_side_effects"]}
                elif operation == "close":
                    peer_info = pair.client.call_native("inspect_peer", [])
                    pair.close()
                    data = {}
                else:
                    raise RuntimeError("unsupported integration fixture operation: " + operation)
                observations.append({"step": step["id"], "status": "ok", "data": data})
            except ComponentError as error:
                observations.append({"step": step["id"], "status": "error", "data": {"error_code": error.code, "message": str(error)}})
        require(peer_info is not None, "MissingPeerEvidence")
        modules = sorted(n for n in sys.modules if n.startswith("py4c_components."))
        output = {"completed": True, "provenance": {"kind": "production", "scope": "python-components",
            "transport": configuration["transport"], "runtime_pids": [os.getpid(), peer_info["pid"]],
            "target": "real Python Peer composition; incomplete full core/CL/Node/SHM"},
            "observations": observations, "loaded_modules": [modules, peer_info["modules"]],
            "source_sha256": {n: hashlib.sha256(open(sys.modules[n].__file__, "rb").read()).hexdigest() for n in modules},
            "peer_source_sha256": peer_info["source_sha256"], "effects": pair.client.trace,
            "roots": pair.client.root_trace, "worker_stdout": pair.stdout.decode() if mode == "socket" else "",
            "worker_stderr": pair.stderr.decode() if mode == "socket" else ""}
        print(json.dumps(output, allow_nan=False))
    finally:
        if pair is not None:
            pair.close()


if __name__ == "__main__":
    main()
