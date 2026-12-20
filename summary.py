"""Verify measurement pairs and export CSV. The sample unit is one full colcon call."""
import csv,json,statistics,sys,re
from pathlib import Path
base=Path(sys.argv[1] if len(sys.argv)>1 else '.')
runs=[]
for f in base.glob('*/metrics.json'):
    r=json.loads(f.read_text())
    if r.get('mode') not in ['stock','tuned']:continue
    assert r['full']['rl_sha256']!=r['inc']['rl_sha256'],str(f)
    assert r['flags']['CCACHE_DISABLE']=='1'
    if runs:
        for field in ['compiler','distro','arch','argv','cpus','flags']: assert r[field]==runs[0][field],field
    lines=(f.parent/'full-events.txt').read_text().splitlines()
    def timeof(marker):
        hits=[float(l.split(']')[0][1:]) for l in lines if marker in l]
        assert len(hits)==1,(f,marker)
        return hits[0]
    start=min(float(l.split(']')[0][1:]) for l in lines if any(k in l for k in ['(s10_sdk_deploy)','(s10_control_core)']) and 'Building CXX object' in l)
    stamp=re.search(r'Finished <<< drdds \[(.*?)\]',(f.parent/'full.log').read_text())
    units={'h':3600,'min':60,'s':1}
    r['drdds_s']=round(sum(float(v)*units[k] for v,k in re.findall(r'([0-9.]+)\s*(h|min|s)',stamp[1])),4) if stamp else None
    stop=timeof('Linking CXX executable rl_deploy')
    inc=(f.parent/'inc-events.txt').read_text()
    assert (r['inc']['objects']==1),f
    assert ('policy_gains.cpp.o' if r['mode']=='tuned' else 'main.cpp.o') in inc
    r['main_window']=round(stop-start,4)
    runs.append(r)
groups={k:[r for r in runs if r['mode']==k] for k in ['stock','tuned']}
assert len(groups['stock'])==len(groups['tuned'])>0
with open(base/'summary.csv','w',newline='') as out:
    w=csv.writer(out)
    w.writerow(['name','mode','full_s','incremental_s','approx_sdk_object_window_s','drdds_reported_s','full_compile_jobs','incremental_compile_jobs'])
    for r in sorted(runs,key=lambda r:r['name']):
        w.writerow([r['name'],r['mode'],round(r['full']['seconds'],4),round(r['inc']['seconds'],4),r['main_window'],r['drdds_s'],r['full']['objects'],r['inc']['objects']])
for stage,limit in [('full',0.2),('inc',0.1)]:
    a,b=(statistics.median(r[stage]['seconds'] for r in g) for g in groups.values())
    print(f'{stage}: {a:.3f}s -> {b:.3f}s; ratio {b/a:.2%}; speedup {a/b:.2f}x; allowed {a*limit:.3f}s; '+('PASS' if b<=a*limit else 'FAIL'))
