"""Execute test-first contracts only through an explicitly selected real subject."""
import argparse
import collections
import hashlib
import json
import math
import copy
import pathlib

from . import next_catalog as catalog
from .runner import ContractFailure, main as run, validate, lookup


def validate_next(case, response, configuration=None, *, production=True):
    component = case['component']
    # Existing component validator uses the original dependency map. The new
    # map is explicit here; never mutate the existing regression controller.
    ordinary = copy.copy(case)
    ordinary['checks'] = [c for c in case['checks'] if c['operator'] != 'near']
    validate(ordinary, response, production=production)
    by_id = {r['step']: r for r in response['observations']}
    def close(actual, expected, tolerance):
        if isinstance(expected, list):
            return (isinstance(actual, list) and len(actual) == len(expected)
                    and all(close(a, b, tolerance) for a, b in zip(actual, expected)))
        return (type(actual) in (int, float) and math.isfinite(actual)
                and abs(actual - expected) <= tolerance)
    for check in case['checks']:
        if check['operator'] == 'near':
            value = lookup(by_id[check['step']], check['path'])
            spec = check['expected']
            if not close(value, spec['value'], spec['absolute_tolerance']):
                raise ContractFailure('Numeric value, shape or tolerance mismatch')
    provenance = response.get('provenance', {})
    expected_scope = 'workflow' if component == 'scientific-workflow' else 'component'
    if provenance.get('scope') != expected_scope or provenance.get('subject') != component:
        raise ContractFailure('Wrong subject or isolation scope')
    if configuration is not None and provenance.get('backend') != configuration['backend']:
        raise ContractFailure('Wrong backend')
    injected, allowed = catalog.DEPENDENCIES[component]
    loaded = response.get('loaded_components')
    if (not isinstance(loaded, list) or any(type(x) is not str for x in loaded)
            or len(set(loaded)) != len(loaded) or component not in loaded
            or set(loaded) - set(allowed)):
        raise ContractFailure('Forbidden, missing or duplicate loaded component')
    from .runner import strict_equal
    if not strict_equal(response.get('injected_interfaces'), injected):
        raise ContractFailure('Missing interface substitutes')
    if production:
        evidence = provenance.get('evidence', {})
        for field in ('source_sha256', 'trace_sha256'):
            value = evidence.get(field)
            if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
                raise ContractFailure('Missing source/trace digest')
        if evidence.get('oracle_imported') is not False:
            raise ContractFailure('Subject imported oracle or did not disclose isolation')


def main(argv=None):
    return run(argv, catalog_cases=catalog.cases, profile_map=catalog.profiles,
               catalog_filter=lambda case, config: case['component'] == config['component'],
               configuration_validator=validate_next, protocol='py4cl3-test-first-v1',
               kind='production-test-first-conformance')


def write_manifest(path):
    root = pathlib.Path(__file__).parent
    result = {'protocol': 'py4cl3-test-first-v1', 'status': 'PENDING; no new subject implemented',
              'case_count': len(catalog.cases),
              'assertion_count': sum(len(c['checks']) for c in catalog.cases),
              'components': dict(collections.Counter(c['component'] for c in catalog.cases)),
              'goals': dict(collections.Counter(str(c['goal']) for c in catalog.cases)),
              'stress_cases': [c['id'] for c in catalog.cases if c['stress']],
              'dependencies': catalog.DEPENDENCIES, 'profiles': catalog.profiles,
              'cases': catalog.cases,
              'source_sha256': {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                                for name in ('next_catalog.py', 'next_fixtures.py', 'next_runner.py', 'runner.py',
                                             'test_next.py', 'benchmark_contract.py', 'test_benchmark_contract.py')}}
    result = json.loads(json.dumps(result, allow_nan=False))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    return result


if __name__ == '__main__':
    raise SystemExit(main())
