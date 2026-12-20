"""Recalculate wall clock ratios from complete, paired colcon invocations."""
from pathlib import Path
import statistics as st, json, sys, csv
root=Path(sys.argv[1])
def compute(name):
    f=root/name
    m=json.loads((f/'metrics.json').read_text())
    assert m["name"]==name and m["mode"]==("stock" if name.startswith("ref") else "tuned")
    assert m['flags']['CCACHE_DISABLE']=='1'
    assert m['inc']['rl_sha256']!=m['full']['rl_sha256']
    assert m['inc']['objects']==1 and m['full']['objects']>0
    inc=(f/'inc-events.txt').read_text()
    assert ('policy_gains.cpp.o' if m['mode']=='tuned' else 'main.cpp.o') in inc
    return m
n=len(list(root.glob('ref[0-9]/metrics.json')))
assert n>=3
values={}
for i in range(1,n+1):
    a,b=[compute(x+str(i)) for x in ('ref','opt')]
    for key in ['compiler','distro','arch','argv','cpus','flags']:
        assert a[key]==b[key],key
    for label in ['full','inc']:
        before,after=a[label]['seconds'],b[label]['seconds']
        row=[before,after,after/before]
        values.setdefault(label,[]).append(row)
final={}
for label,pairs in values.items():
    x,y,z=map(st.median,zip(*pairs))
    goal=.15 if label=='full' else .013
    print(label,'raw pairs:',[[round(t,6) for t in row] for row in pairs])
    print(f'{label}: median time {x:.4f} s -> {y:.4f} s, ratio {y/x*100:.3f}%; median of paired ratios {z*100:.3f}%')
    final[label]={'raw':pairs,'median_ref':x,'median_opt':y,'ratio_of_medians':y/x,'median_ratio':z,'meets_stretch_median':y/x<=goal,'pairs_in_goal':sum(pair[2]<=goal for pair in pairs),'pairs_in_bounty':sum(pair[2]<=(.2 if label=='full' else .1) for pair in pairs)}
if len(sys.argv)>2:
    with open(sys.argv[2],'x') as f:json.dump(final,f,indent=2)

