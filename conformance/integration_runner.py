"""Initial Python-only subset; never claims the CL/Node/SHM profiles passed."""
import sys
from .catalog import cases
from .runner import ContractFailure, main as run, validate

profiles = {
    "python-local-direct": {"placement": "local-runtime", "transport": "direct",
        "runtimes": ["Python1", "Python2"], "capabilities": ["core"], "partial_core": True,
        "scope": "initial Python-native value/CALL subset; same interpreter"},
    "python-process-socket": {"placement": "independent", "transport": "unix-socket",
        "runtimes": ["Python1", "Python2"], "capabilities": ["core"], "partial_core": True,
        "scope": "initial Python-native value/CALL subset; independent Python processes"},
}


def unsupported(value):
    if type(value) is dict:
        if value.get("type") == "float32" or (value.get("type") == "null" and value.get("kind") != "python-none"):
            return True
        return any(unsupported(v) for v in value.values())
    return type(value) is list and any(unsupported(v) for v in value)


selected = [c for c in cases if
    (c["id"].startswith("values/") and not any(unsupported(s["args"]) for s in c["steps"])) or
    c["id"] in {"calls/positional", "calls/empty-arguments", "calls/missing-arguments", "calls/unknown-callable"}]


def validate_python(case, response, configuration):
    validate(case, response)
    provenance = response["provenance"]
    if provenance.get("scope") != "python-components" or provenance.get("transport") != configuration["transport"]:
        raise ContractFailure("wrong integration implementation scope")
    pids = provenance.get("runtime_pids")
    if not isinstance(pids, list) or len(pids) != 2 or any(type(p) is not int or p <= 0 for p in pids):
        raise ContractFailure("missing actual runtime PID observations")
    same_process = configuration["transport"] == "direct"
    if (pids[0] == pids[1]) != same_process:
        raise ContractFailure("runtime placement does not match selected profile")
    required = {"py4c_components." + n for n in ["contract", "endpoint", "ownership", "buffers", "codec",
                                               "allocator", "transport", "runtime_python", "gc_policy", "composition"]}
    if not all(required <= set(group) for group in response.get("loaded_modules", [])) or len(response.get("loaded_modules", [])) != 2:
        raise ContractFailure("missing actual component import inventory")


def main(argv=None):
    return run(argv, catalog_cases=selected, profile_map=profiles, configuration_validator=validate_python,
               kind="initial-python-integration-subset")


if __name__ == "__main__":
    raise SystemExit(main())
