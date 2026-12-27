"""Regenerate the publication plot from committed comparison data."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
summary=json.loads((ROOT/'paired-public-summary.json').read_text())
labels=[]; wall=[];cpu=[]
for report in summary['reports']:
    for row in report['metrics']:
        labels.append(report['candidate']+' / '+report['baseline']+' — '+row['workload'])
        wall.append(row['wall_speedup_baseline_over_candidate'])
        cpu.append(row['cpu_ratio_baseline_over_candidate'])
fig,axes=plt.subplots(1,2,figsize=(15,8),sharey=True)
for ax,values,title in zip(axes,[wall,cpu],['Wall-time speedup','CPU-use speedup']):
    for i,v in enumerate(values):
        r=v['ratio_baseline_over_candidate']
        lo,hi=v['exploratory_95pct_hierarchical_bootstrap_interval']
        color='#24824b' if lo>1 else ('#bd3939' if hi<1 else '#666666')
        ax.errorbar(r,i,xerr=[[r-lo],[hi-r]],fmt='o',color=color,capsize=3)
    ax.axvline(1,color='black',linestyle='--',linewidth=1)
    ax.set_xscale('log');ax.set_xlim(.02,3)
    ax.grid(axis='x',alpha=.2);ax.set_title(title)
    ax.set_xlabel('baseline / py4cl3 (> 1 favors py4cl3)')
axes[0].set_yticks(range(len(labels)),labels);axes[0].invert_yaxis()
fig.suptitle('py4cl3 performance baseline — 2026-12-26',fontsize=16)
fig.text(.5,.02,'30 independent balanced, randomized AB/BA pairs per comparison; 95% bootstrap intervals.',ha='center')
fig.tight_layout(rect=(0,.045,1,.94))
fig.savefig(ROOT/'comparison.svg');fig.savefig(ROOT/'comparison.png',dpi=140)


svg = ROOT / "comparison.svg"
svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines()) + "\n")
