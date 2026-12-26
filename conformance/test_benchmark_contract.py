"""Hostile inputs to the benchmark judge; synthetic timings are controller only."""
import copy
import unittest

from .benchmark_contract import BASELINES, WORKLOADS, gate, interval
from .next_catalog import cases, profiles
from .interface_catalog import cases as public_cases, profiles as public_profiles
from .interface_runner import applies as public_applies
from .runner import ContractFailure


def fixture():
    samples = []
    for workload, work in WORKLOADS.items():
        for baseline in BASELINES:
            for repeat in range(3):
                for pair in range(20):
                    samples.append({'workload': workload, 'baseline': baseline, 'repeat': repeat,
                                    'pair': pair, 'work': copy.deepcopy(work), 'warmup_excluded': True,
                                    'order': 'candidate-first' if pair % 2 else 'baseline-first',
                                    'cpu_scope': ['cl', 'python'], 'candidate_digest': 'same-computed-output', 'baseline_digest': 'same-computed-output',
                                    'reference': {'wall_ns': 100, 'cpu_ns': 100, 'p99_ns': 100, 'throughput': 100},
                                    'candidate': {'wall_ns': 70, 'cpu_ns': 80, 'p99_ns': 90, 'throughput': 140}})
    return {'kind': 'controller-fixture', 'functional_status': 'PASS', 'reliability_status': 'PASS',
            'environment_sha256': 'a'*64, 'candidate_source_sha256': 'b'*64,
            'baseline_source_sha256': 'c'*64, 'raw_samples_sha256': 'd'*64,
            'accounting': 'all-participant-cpu-and-wall-including-conversion-and-access', 'samples': samples,
            'interface_conformance': [{'profile': name, 'case_id': c['id'], 'status': 'PASS', 'kind': 'controller-fixture'}
                                      for name, p in public_profiles.items() for c in public_cases if public_applies(c, p)],
            'conformance': [{'profile': name, 'case_id': c['id'], 'status': 'PASS', 'kind': 'controller-fixture'}
                            for name, p in profiles.items() for c in cases if p['component'] == c['component']]}


class BenchmarkJudgeTests(unittest.TestCase):
    def test_fixture_never_establishes_production_superiority(self):
        with self.assertRaises(ContractFailure):
            gate(fixture())
        result = gate(fixture(), production=False)
        self.assertEqual(result['status'], 'CONTROLLER_ONLY')
        self.assertFalse(result['production_execution'])
        self.assertEqual(len(result['intervals']), len(WORKLOADS)*len(BASELINES)*3)

    def test_interval_is_reproducible_and_rejects_bad_measurements(self):
        self.assertEqual(interval([.8]*20), interval([.8]*20))
        for values in ([1]*19, [True]*20, [0]*20, [-1]*20, [float('nan')]*20, [float('inf')]*20):
            with self.assertRaises(ContractFailure):
                interval(values)

    def test_happy_digest_cannot_hide_wrong_work_warmup_or_omitted_cpu(self):
        for field, value in (('work', {'operations': 1}), ('warmup_excluded', False),
                             ('baseline_digest', 'different'), ('order', 'unspecified')):
            report = fixture()
            report['samples'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ContractFailure):
                gate(report, production=False)
        report = fixture()
        report['accounting'] = 'client-only-cpu'
        with self.assertRaises(ContractFailure):
            gate(report, production=False)

    def test_missing_duplicate_nonfinite_zero_and_boolean_samples_fail(self):
        for fault in ('missing-group', 'duplicate', 'nan', 'negative', 'zero', 'boolean', 'missing-metric', 'malformed', 'unbalanced'):
            report = fixture()
            if fault == 'missing-group':
                report['samples'] = report['samples'][20:]
            elif fault == 'duplicate':
                report['samples'].append(report['samples'][0])
            elif fault == 'missing-metric':
                del report['samples'][0]['candidate']['cpu_ns']
            elif fault == 'malformed':
                report['samples'][0] = {}
            elif fault == 'unbalanced':
                for row in report['samples'][:20]:
                    row['order'] = 'candidate-first'
            else:
                report['samples'][0]['candidate']['wall_ns'] = {'nan': float('nan'), 'negative': -1,
                                                               'zero': 0, 'boolean': True}[fault]
            with self.subTest(fault=fault), self.assertRaises(ContractFailure):
                gate(report, production=False)

    def test_each_primary_workload_and_repeat_must_not_regress(self):
        for workload in WORKLOADS:
            report = fixture()
            for row in report['samples']:
                if row['workload'] == workload and row['repeat'] == 2:
                    row['candidate']['cpu_ns'] = 106
            with self.subTest(workload=workload), self.assertRaises(ContractFailure):
                gate(report, production=False)

    def test_speedup_cannot_hide_tail_or_throughput_regression(self):
        for metric, value in (('p99_ns', 106), ('throughput', 94)):
            report = fixture()
            for row in report['samples'][:20]:
                row['candidate'][metric] = value
            with self.assertRaises(ContractFailure):
                gate(report, production=False)

    def test_each_baseline_needs_both_fast_routes_in_every_repeat(self):
        for baseline in BASELINES:
            report = fixture()
            for row in report['samples']:
                if row['baseline'] == baseline and row['repeat'] == 1 and row['work']['route'] == 'shm':
                    row['candidate']['wall_ns'] = 90
            with self.subTest(baseline=baseline), self.assertRaises(ContractFailure):
                gate(report, production=False)

    def test_missing_functionality_reliability_and_receipts_fail(self):
        for field in ('functional_status', 'reliability_status', 'environment_sha256', 'raw_samples_sha256'):
            report = fixture()
            report[field] = 'PENDING'
            with self.assertRaises(ContractFailure):
                gate(report, production=False)


    def test_pending_and_missing_conformance_cannot_unlock_benchmark(self):
        for fault in ('pending', 'missing', 'duplicate'):
            report = fixture()
            if fault == 'pending':
                report['conformance'][0]['status'] = 'PENDING'
            elif fault == 'missing':
                report['conformance'].pop()
            else:
                report['conformance'].append(report['conformance'][0])
            with self.assertRaises(ContractFailure):
                gate(report, production=False)

    def test_fast_average_with_unstable_tail_is_not_a_clear_win(self):
        ci = interval([0.5]*19 + [100.0])
        self.assertGreater(ci[1], 1.0)

    def test_client_only_cpu_is_rejected_even_when_fast(self):
        report = fixture()
        report['samples'][0]['cpu_scope'] = ['cl']
        with self.assertRaises(ContractFailure):
            gate(report, production=False)


    def test_public_interface_pending_missing_or_wrong_mode_blocks_superiority(self):
        for fault in ('pending', 'missing', 'wrong-mode', 'duplicate'):
            report = fixture()
            if fault == 'pending':
                report['interface_conformance'][0]['status'] = 'PENDING'
            elif fault == 'missing':
                report['interface_conformance'].pop()
            elif fault == 'duplicate':
                report['interface_conformance'].append(report['interface_conformance'][0])
            else:
                report['interface_conformance'][0]['profile'] = 'not-a-tested-mode'
            with self.subTest(fault=fault), self.assertRaises(ContractFailure):
                gate(report, production=False)


if __name__ == '__main__':
    unittest.main()
