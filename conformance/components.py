"""Run one real component with only its specified interface substitutes."""
from .component_catalog import DEPENDENCIES, cases, profiles
from .runner import ContractFailure, main as run, strict_equal, validate


def validate_component(case, response, configuration=None, *, production=True):
    validate(case, response, production=production)
    provenance = response.get("provenance", {})
    component = case["component"]
    if provenance.get("scope") != "component" or provenance.get("subject") != component:
        raise ContractFailure("Wrong component or integration result supplied")
    loaded = response.get("loaded_components")
    injected, allowed = DEPENDENCIES[component]
    if (not isinstance(loaded, list) or any(type(x) is not str for x in loaded)
            or len(loaded) != len(set(loaded)) or component not in loaded
            or set(loaded) - set(allowed)):
        raise ContractFailure("Component loaded forbidden or unreported dependencies")
    if not strict_equal(response.get("injected_interfaces"), injected):
        raise ContractFailure("Required interface substitutes were not installed")
    if configuration is not None and provenance.get("backend") != configuration["backend"]:
        raise ContractFailure("Wrong runtime/transport backend supplied")


def main(argv=None):
    return run(argv, catalog_cases=cases, profile_map=profiles,
               catalog_filter=lambda case, config: case["component"] == config["component"],
               configuration_validator=validate_component,
               protocol="py4c-component-v1", kind="production-component-conformance")


if __name__ == "__main__":
    raise SystemExit(main())
