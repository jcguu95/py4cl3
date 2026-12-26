"""Test-only public-interface controller; never implements the proposed API."""
import collections
import copy
import hashlib
import json
import pathlib

from .interface_catalog import cases, profiles
from .interface_contract import API, RULES, VERSION
from .runner import ContractFailure, main as run, validate


def applies(case, profile):
    return case['modes'] is None or profile['backend'] in case['modes']


def form_digest(form):
    return hashlib.sha256(form.encode('utf-8')).hexdigest()


def validate_interface(case, response, configuration=None, *, production=True):
    ordinary = copy.copy(case)
    ordinary['checks'] = [c for c in case['checks'] if c['operator'] != 'near']
    validate(ordinary, response, production=production)
    # Reuse the independent numeric comparison, not component provenance rules.
    from .runner import lookup
    import math
    def close(actual, expected, tolerance):
        if isinstance(expected, list):
            return (isinstance(actual, list) and len(actual) == len(expected)
                    and all(close(a, b, tolerance) for a, b in zip(actual, expected)))
        return type(actual) in (int, float) and math.isfinite(actual) and abs(actual-expected) <= tolerance
    rows = {r['step']: r for r in response['observations']}
    for check in case['checks']:
        if check['operator'] == 'near':
            actual = lookup(rows[check['step']], check['path'])
            if not close(actual, check['expected']['value'], check['expected']['absolute_tolerance']):
                raise ContractFailure('Numeric value or shape mismatch')
    provenance = response.get('provenance', {})
    if (provenance.get('scope') != 'public-interface' or provenance.get('entrypoint') != 'py'
            or provenance.get('contract_version') != VERSION):
        raise ContractFailure('Wrong API scope or contract revision')
    if configuration is not None and (provenance.get('backend') != configuration['backend']
                                      or not applies(case, configuration)):
        raise ContractFailure('Wrong or inapplicable backend')
    for step in case['steps']:
        if step['op'] == 'eval_cl':
            evaluation = rows[step['id']].get('evaluation', {})
            if evaluation != {'entrypoint': 'py', 'form_sha256': form_digest(step['args']['form'])}:
                raise ContractFailure('Missing or mismatched public CL evaluation')
    if production:
        if (provenance.get('oracle_imported') is not False
                or type(provenance.get('silent_fallbacks')) is not int or provenance['silent_fallbacks'] != 0):
            raise ContractFailure('Oracle imported or backend fallback not ruled out')
        for field in ('source_sha256', 'trace_sha256'):
            digest = provenance.get(field)
            if not isinstance(digest, str) or len(digest) != 64 or any(x not in '0123456789abcdef' for x in digest):
                raise ContractFailure('Missing source/trace receipt')
        people = provenance.get('participants')
        if (not isinstance(people, list) or len(people) != 2 or
                {p.get('language') for p in people if isinstance(p, dict)} != {'cl', 'python'} or
                any(not isinstance(p, dict) or type(p.get('pid')) is not int or p['pid'] <= 0 for p in people)):
            raise ContractFailure('Need real CL and Python participants')
        mode = profiles.get(provenance.get('backend'))
        if mode is None or (people[0]['pid'] == people[1]['pid']) != (mode['mode'] == 'embedded'):
            raise ContractFailure('Physical placement does not match mode')
        if provenance.get('waiting') != mode['waiting']:
            raise ContractFailure('Wrong SHM wait policy')


def main(argv=None):
    return run(argv, catalog_cases=cases, profile_map=profiles,
               catalog_filter=applies, configuration_validator=validate_interface,
               protocol=VERSION, kind='production-public-interface-conformance')


def write_manifest(path):
    root = pathlib.Path(__file__).parent
    names = ('interface_contract.py', 'interface_catalog.py', 'interface_runner.py',
             'interface_python_fixture.py', 'interface_reader.lisp', 'test_interface.py')
    result = {'protocol': VERSION, 'status': 'PENDING; tests are normative, API not implemented',
              'api': API, 'rules': RULES, 'profiles': profiles, 'cases': cases,
              'case_count': len(cases), 'assertion_count': sum(len(c['checks']) for c in cases),
              'areas': dict(collections.Counter(c['area'] for c in cases)),
              'executions': {name: sum(applies(c, p) for c in cases) for name, p in profiles.items()},
              'rule_cases': {rule: [c['id'] for c in cases if rule in c['rules']] for rule in RULES},
              'source_sha256': {name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in names}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    return result


def reader_data(path):
    """Only symbol declarations and source strings: the reader never evaluates."""
    def string(s):
        return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'
    forms = [s['args']['form'] for c in cases for s in c['steps'] if s['op'] == 'eval_cl']
    forms += [form for c in cases for s in c['steps'] if s['op'] == 'run_public_interface_churn'
              for form in s['args']['public_forms'].values()]
    data = '(' + '(' + ' '.join(string(name.upper()) for name in API) + ')\n(' + '\n'.join(string(f) for f in forms) + '))\n'
    path.write_text(data)
    return len(forms)


if __name__ == '__main__':
    raise SystemExit(main())
