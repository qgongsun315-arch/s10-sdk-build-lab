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
assert n==6
values={}
for i in range(1,n+1):
    a,b=[compute(x+str(i)) for x in ('ref','opt')]
    old=compute('old'+str(i))
    assert old['patch_sha256']=='3eda45c11e40b66dac85b29df2dd80e1733c7c2c97f067d88dedefdc7de81b92'
    assert b['patch_sha256']==__import__('hashlib').sha256((root/'S10-build.patch').read_bytes()).hexdigest()
    for key in ['compiler','distro','arch','argv','cpus','flags']:
        assert a[key]==b[key]==old[key],key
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
    final[label]['maximum_ratio']=max(row[2] for row in pairs)
    final[label]['all_in_goal']=all(row[2]<=goal for row in pairs)
    old_times=[compute('old'+str(i))[label]['seconds'] for i in range(1,n+1)]
    final[label]['v14']=old_times
    final[label]['v14_pairs_in_goal']=sum(o<=p[0]*goal for o,p in zip(old_times,pairs))
    final[label]['v14_max_ratio']=max(o/p[0] for o,p in zip(old_times,pairs))
    final[label]['v14_range']=max(old_times)-min(old_times)
    final[label]['v15_range']=max(p[1] for p in pairs)-min(p[1] for p in pairs)
    final[label]['v15_worst_seconds']=max(p[1] for p in pairs)
    final[label]['v15_best_seconds']=min(p[1] for p in pairs)
    final[label]['v15_faster_count']=sum(p[1]<o for o,p in zip(old_times,pairs))
    print('Worst case',label,round(100*final[label]['maximum_ratio'],4),'percent / V14 median',st.median(old_times))
if len(sys.argv)>2:
    with open(sys.argv[2],'x') as f:json.dump(final,f,indent=2)

