"""Summarize the archived same-host SDK measurements. No build or network needed."""
from pathlib import Path
import csv, json, statistics as st, sys
folder=Path(sys.argv[1] if len(sys.argv)>1 else "evidence")
groups={"upstream":"ref","v7":"previous/old","v8":"opt"}
runs={tag:[json.loads((folder/(pattern+str(i))/'metrics.json').read_text()) for i in range(1,4)] for tag, pattern in groups.items()}
base=runs["upstream"][0]
for tag,items in runs.items():
    for d in items:
        for key in ['argv','cpus','compiler','distro','arch','flags']:
            if d[key]!=base[key]:raise ValueError(f'{tag}: mismatched {key}')
        if d["mode"]!=("stock" if tag=="upstream" else "tuned"):raise ValueError(d["name"])
        if d["flags"]["CCACHE_DISABLE"]!="1" or d["full"]["rl_sha256"]==d["inc"]["rl_sha256"]:
            raise ValueError('Cache flag or binary hash check failed')
        if d["inc"]["objects"]!=1: raise ValueError('unexpected incremental compile count')
def values(tag,stage):return [r[stage]['seconds'] for r in runs[tag]]
def table(stage):
    x,y,z=[values(tag,stage) for tag in groups]
    def row(label,a,b,c):
        return [label,stage,*[round(t,6) for t in [a,b,c]],round(100*c/a,4),round(100*(b-c)/b,4)]
    return [row(str(i+1),*vals) for i,vals in enumerate(zip(x,y,z))]+[row("median",*map(st.median,(x,y,z)))]
with (folder/'comparisons.csv').open('w',newline='') as f:
    out=csv.writer(f)
    out.writerow(['pair','stage','upstream_seconds','v7_seconds','v8_seconds','v8_pct_of_upstream','v8_time_saved_pct_vs_v7'])
    for stage in ['full','inc']:
        rows=table(stage)
        out.writerows(rows)
        print(stage,rows[-1])
        print('v8 faster than v7:',sum(r[3]>r[4] for r in rows[:-1]),'/ 3')
        print('v8 worst: {:.4f} s'.format(max(values('v8',stage))))
