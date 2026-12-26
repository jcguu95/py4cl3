"""Test-only paired benchmark gate; never executes or implements a backend.

Ratios use paired log measurements and a seeded percentile bootstrap. A result
is accepted only for each predeclared workload, baseline and independent repeat.
No invented timing fixtures can establish production superiority.
"""
import math
import random

from .runner import ContractFailure
from .next_catalog import cases, profiles
from .interface_catalog import cases as public_cases, profiles as public_profiles
from .interface_runner import applies as public_applies

WORKLOADS = {'small-call': {'route': 'embedded', 'operations': 100000, 'payload_bytes': 8},
             'callback': {'route': 'embedded', 'operations': 10000, 'payload_bytes': 8},
             'large-array': {'route': 'shm', 'operations': 128, 'payload_bytes': 8388608},
             'strided-array': {'route': 'shm', 'operations': 128, 'payload_bytes': 8388608},
             'ode-plot': {'route': 'socket', 'operations': 1, 'payload_bytes': 0}}
BASELINES = ('py4cl2', 'socket-reference')


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def interval(ratios, seed=41, draws=2000):
    if len(ratios) < 20 or not all(positive(x) for x in ratios):
        raise ContractFailure('Need at least 20 positive finite paired samples')
    logs = [math.log(x) for x in ratios]
    rng = random.Random(seed)
    means = sorted(math.exp(sum(rng.choices(logs, k=len(logs))) / len(logs)) for _ in range(draws))
    return [means[int(draws * .025)], means[min(draws - 1, int(draws * .975))]]


def gate(report, *, production=True):
    if production and report.get('kind') != 'production-benchmark':
        raise ContractFailure('Controller fixtures cannot establish superiority')
    if report.get('functional_status') != 'PASS' or report.get('reliability_status') != 'PASS':
        raise ContractFailure('Functionality and reliability must pass first')
    expected_conformance = {(name, c['id']) for name, p in profiles.items() for c in cases
                            if p['component'] == c['component']}
    conformance = report.get('conformance', [])
    seen = set()
    for row in conformance:
        if not isinstance(row, dict):
            raise ContractFailure('Malformed conformance receipt')
        identity = (row.get('profile'), row.get('case_id'))
        if identity in seen or identity not in expected_conformance or row.get('status') != 'PASS':
            raise ContractFailure('Missing, duplicate, pending or failed conformance case')
        if production and row.get('kind') != 'production':
            raise ContractFailure('Controller conformance cannot unlock production benchmark')
        seen.add(identity)
    if seen != expected_conformance:
        raise ContractFailure('All component/backend/workflow contracts must pass first')
    expected_public = {(name, c['id']) for name, p in public_profiles.items() for c in public_cases
                       if public_applies(c, p)}
    seen_public = set()
    for row in report.get('interface_conformance', []):
        if not isinstance(row, dict):
            raise ContractFailure('Malformed public interface receipt')
        identity = (row.get('profile'), row.get('case_id'))
        if identity in seen_public or identity not in expected_public or row.get('status') != 'PASS':
            raise ContractFailure('Pending/failed/duplicate public interface case')
        if production and row.get('kind') != 'production':
            raise ContractFailure('Controller public API results cannot establish superiority')
        seen_public.add(identity)
    if seen_public != expected_public:
        raise ContractFailure('Every public API case/mode must pass before benchmark acceptance')
    for field in ('environment_sha256', 'candidate_source_sha256', 'baseline_source_sha256', 'raw_samples_sha256'):
        digest = report.get(field)
        if not isinstance(digest, str) or len(digest) != 64 or any(x not in '0123456789abcdef' for x in digest):
            raise ContractFailure('Missing immutable environment/source/sample receipt')
    if report.get('accounting') != 'all-participant-cpu-and-wall-including-conversion-and-access':
        raise ContractFailure('Incomplete CPU/conversion accounting')
    samples = report.get('samples', [])
    expected = {(w, b, r) for w in WORKLOADS for b in BASELINES for r in range(3)}
    grouped = {}
    pair_ids = set()
    required = {'wall_ns', 'cpu_ns', 'p99_ns', 'throughput'}
    for row in samples:
        if not isinstance(row, dict) or any(f not in row for f in ('workload', 'baseline', 'repeat', 'pair')):
            raise ContractFailure('Malformed sample')
        if type(row['repeat']) is not int or type(row['pair']) is not int or row['pair'] < 0:
            raise ContractFailure('Invalid repeat or pair identity')
        key = (row['workload'], row['baseline'], row['repeat'])
        if key not in expected:
            raise ContractFailure('Unexpected workload, baseline or repeat')
        identity = key + (row['pair'],)
        if identity in pair_ids:
            raise ContractFailure('Duplicate sample pair')
        pair_ids.add(identity)
        if row.get('work') != WORKLOADS[key[0]] or row.get('warmup_excluded') is not True:
            raise ContractFailure('Unmatched work or included warmup')
        if row.get('order') not in ('candidate-first', 'baseline-first'):
            raise ContractFailure('Missing balanced run order')
        if row.get('candidate_digest') != row.get('baseline_digest') or not row.get('candidate_digest'):
            raise ContractFailure('Unmatched results or data access')
        if row.get('cpu_scope') != ['cl', 'python']:
            raise ContractFailure('Both language participants must be accounted for')
        for side in ('candidate', 'reference'):
            metrics = row.get(side, {})
            if set(metrics) != required or not all(positive(v) for v in metrics.values()):
                raise ContractFailure('Missing or non-finite benchmark metric')
        grouped.setdefault(key, []).append(row)
    if set(grouped) != expected:
        raise ContractFailure('Incomplete workload/baseline/repeat matrix')
    summary = {}
    repeat_wins = {b: {r: set() for r in range(3)} for b in BASELINES}
    for key, rows in sorted(grouped.items()):
        orders = [r['order'] for r in rows]
        if abs(orders.count('candidate-first') - orders.count('baseline-first')) > 1:
            raise ContractFailure('Unbalanced pair ordering')
        ci = {metric: interval([r['candidate'][metric] / r['reference'][metric] for r in rows])
              for metric in required}
        if any(ci[m][1] > 1.05 for m in ('wall_ns', 'cpu_ns', 'p99_ns')) or ci['throughput'][0] < .95:
            raise ContractFailure('Primary workload regression: ' + repr(key))
        route = WORKLOADS[key[0]]['route']
        if ci['wall_ns'][1] <= .8 and ci['cpu_ns'][1] <= 1.0 and ci['throughput'][0] >= 1.2:
            repeat_wins[key[1]][key[2]].add(route)
        summary['/'.join(map(str, key))] = ci
    for baseline in BASELINES:
        for repeat in range(3):
            if not {'embedded', 'shm'} <= repeat_wins[baseline][repeat]:
                raise ContractFailure('Each repeat needs a clear win for both fast routes against ' + baseline)
    return {'status': 'PASS' if production else 'CONTROLLER_ONLY', 'intervals': summary,
            'thresholds': {'max_regression_ratio': 1.05, 'clear_wall_ratio': .8,
                           'clear_throughput_ratio': 1.2}, 'production_execution': production}
