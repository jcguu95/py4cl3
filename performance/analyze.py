"""Paired exploratory statistics from existing receipts; never executes backends."""
import argparse, collections, json, math, pathlib, random, statistics

METRICS = {
    'wall_s_per_op': lambda r: r['wall_s'] / r['operations'],
    'cpu_s_per_op': lambda r: r['cpu_s'] / r['operations'],
    'p99_s': lambda r: r['p99_s'],
    'p1_s': lambda r: r['p1_s'],
    'p50_s': lambda r: r['p50_s'],
    'mean_call_s': lambda r: r['mean_call_s'],
}


def read_rows(directories):
    rows, failures = [], []
    for directory in directories:
        directory = pathlib.Path(directory)
        manifest_path = directory / 'manifest.json'
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        attempts = {a['jsonl']: a for a in manifest.get('attempts', [])}
        for file in sorted(directory.glob('round-*.jsonl')):
            attempt = attempts.get(file.name)
            if attempt is None:
                # A live attempt has no terminal receipt yet: retain, do not treat as complete.
                continue
            ordinal = collections.Counter()
            for line in file.read_text().splitlines():
                r = json.loads(line)
                r.update(round=attempt['round'], attempt=file.stem, source=str(directory))
                if r.get('status') in ('ERROR', 'UNKNOWN'):
                    failures.append(r)
                if r.get('status') != 'PASS' or 'operations' not in r:
                    continue
                key = (r['backend'], r['workload'])
                r['sample_ordinal'] = ordinal[key]
                ordinal[key] += 1
                rows.append(r)
    return rows, failures


def percentile(values, q):
    values = sorted(values)
    index = (len(values) - 1) * q
    lo, hi = math.floor(index), math.ceil(index)
    return values[lo] * (hi - index) + values[hi] * (index - lo) if hi != lo else values[lo]


def geometric(values):
    return math.exp(statistics.mean(math.log(v) for v in values))


def analyze(directories, baseline, candidate, resamples=5000):
    rows, failures = read_rows(directories)
    grouped = collections.defaultdict(dict)
    for r in rows:
        if r['backend'] not in (baseline, candidate):
            continue
        key = (r['backend'], r['workload'], r['round'], r['sample_ordinal'])
        if key in grouped:
            raise ValueError('Duplicate pairing key; do not merge replayed or different experiments: ' + str(key))
        grouped[key] = r
    workloads = sorted({r['workload'] for r in rows})
    comparisons, unavailable = [], []
    rng = random.Random(20261226)
    for workload in workloads:
        sessions = collections.defaultdict(list)
        for (backend, w, repeat, ordinal), c in grouped.items():
            if backend != candidate or w != workload:
                continue
            b = grouped.get((baseline, w, repeat, ordinal))
            if b is None:
                continue
            if b['operations'] != c['operations'] or b['result'] != c['result']:
                raise ValueError('Mismatched work or results for ' + workload)
            sessions[repeat].append((b, c))
        if not sessions:
            unavailable.append({'workload': workload, 'reason': 'No paired completed correct measurements'})
            continue
        report = {'workload': workload, 'candidate': candidate, 'baseline': baseline,
                  'independent_paired_sessions': len(sessions),
                  'paired_measurements': sum(map(len, sessions.values())), 'metrics': {}}
        for name, get in METRICS.items():
            # Nonzero measurement is required; never manufacture a CPU speedup from a zero tick.
            valid = {repeat: [(get(b), get(c)) for b, c in pairs if get(b) > 0 and get(c) > 0]
                     for repeat, pairs in sessions.items()}
            valid = {repeat: pairs for repeat, pairs in valid.items() if pairs}
            if not valid:
                report['metrics'][name] = {'status': 'unavailable: CPU/timer resolution'}
                continue
            session_ratios = [statistics.median(b for b, c in pairs) /
                              statistics.median(c for b, c in pairs) for pairs in valid.values()]
            ratios, repeats = [], list(valid)
            for _ in range(resamples):
                sampled = []
                for repeat in rng.choices(repeats, k=len(repeats)):
                    pairs = valid[repeat]
                    pairs = rng.choices(pairs, k=len(pairs))
                    sampled.append(statistics.median(b for b, c in pairs) /
                                   statistics.median(c for b, c in pairs))
                ratios.append(geometric(sampled))
            report['metrics'][name] = {
                'ratio_baseline_over_candidate': geometric(session_ratios),
                'exploratory_95pct_hierarchical_bootstrap_interval': [percentile(ratios, .025), percentile(ratios, .975)],
                'independent_paired_sessions': len(valid),
                'session_ratios': session_ratios,
            }
        comparisons.append(report)
    return {'interpretation': 'Ratios above 1 favor the candidate. Exploratory intervals with few independent sessions do not establish a publication-quality superiority claim.',
            'independence': 'Sessions are the independent clusters; samples within a session are repeated measurements.',
            'comparisons': comparisons, 'unavailable': unavailable,
            'input_corpus_failure_count': len(failures),
            'failures': [r for r in failures if r.get('backend') in (baseline, candidate)]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('directories', nargs='+')
    p.add_argument('--baseline', required=True)
    p.add_argument('--candidate', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--resamples', type=int, default=5000)
    a = p.parse_args()
    output = pathlib.Path(a.output)
    if output.exists():
        p.error('Refusing to overwrite an existing analysis receipt')
    output.write_text(json.dumps(analyze(a.directories, a.baseline, a.candidate, a.resamples), indent=2))


if __name__ == '__main__':
    main()
