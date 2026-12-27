"""Regenerate the native performance figure from committed paired statistics."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
root=Path(__file__).resolve().parent
reports=json.loads((root/'comparisons.json').read_text())['reports']
labels=[];wall=[];cpu=[]
for report in reports:
 for row in sorted(report['comparisons'],key=lambda row:row['workload']):
  labels.append(report['baseline']+' — '+row['workload'])
  wall.append(row['metrics']['wall_s_per_op']);cpu.append(row['metrics']['cpu_s_per_op'])
fig,axes=plt.subplots(1,2,figsize=(12,5),sharey=True)
for ax,values,title in zip(axes,[wall,cpu],['Wall-time speedup','CPU-use speedup']):
 for i,v in enumerate(values):
  x=v['ratio_baseline_over_candidate'];lo,hi=v['exploratory_95pct_hierarchical_bootstrap_interval']
  ax.errorbar(x,i,xerr=[[x-lo],[hi-x]],fmt='o',capsize=3,color='#bd3939' if hi<1 else '#666666')
 ax.axvline(1,color='black',linestyle='--');ax.set_xscale('log');ax.set_xlim(.1,2)
 ax.grid(axis='x',alpha=.2);ax.set_title(title);ax.set_xlabel('baseline / native py4cl3 (> 1 favors py4cl3)')
axes[0].set_yticks(range(len(labels)),labels);axes[0].invert_yaxis()
fig.suptitle('JSON-free embedded baseline — 2026-12-26')
fig.tight_layout();fig.savefig(root/'comparison.svg');fig.savefig(root/'comparison.png',dpi=140)
p=root/'comparison.svg';p.write_text('\n'.join(line.rstrip() for line in p.read_text().splitlines())+'\n')
