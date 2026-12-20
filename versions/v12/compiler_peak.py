"""Independent diagnostic run in a private Docker PID namespace. Excluded from timing."""
import os, subprocess as sp, sys, time, json
from pathlib import Path
if not Path('/.dockerenv').exists() or {x.name for x in Path('/sys/class/net').iterdir()} != {'lo'}:
    sys.exit('Run only in a separate --network=none Docker container with its own PID namespace.')
if len(sys.argv)!=3 or sys.argv[2] not in ['stock','tuned']:
    sys.exit('usage: python3 compiler_peak.py <fresh-name> stock|tuned')
name,mode=sys.argv[1:]
assert name.isalnum() and not Path(name).exists()
budget=int(os.environ["CMAKE_BUILD_PARALLEL_LEVEL"])
report=dict(mode=mode,budget=budget,affinity=sorted(os.sched_getaffinity(0)),
            measured='observed GNU cc1 and cc1plus processes; diagnostics only')
with open(name+'-diagnostic.log','x') as log:
    proc=sp.Popen(['python3','bench.py',name,mode],stdout=log,stderr=sp.STDOUT)
    samples=peak=active=0
    while proc.poll() is None:
        count=0
        for path in Path('/proc').glob('[0-9]*/comm'):
            try:
                if path.read_text().strip() in ('cc1','cc1plus'):
                    count+=1
            except (FileNotFoundError,ProcessLookupError):
                pass
        samples+=1
        peak=max(peak,count)
        active+=int(count>0)
        time.sleep(0.01)
    if proc.returncode!=0: sys.exit('Diagnostic run failed; see '+name+'-diagnostic.log')
report.update(samples=samples,samples_with_compiler=active,observed_peak=peak)
print(json.dumps(report))
Path(name+'-diagnostic.json').write_text(json.dumps(report,indent=2)+'\n')
assert 0 < peak <= budget

