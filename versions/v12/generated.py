"""Recheck actual generated files from clean runs with the same Python hash seed."""
import hashlib, json, sys
from pathlib import Path
def snapshot(name):
    root=Path(name)/'build/drdds'
    data={}
    for f in root.glob('rosidl*/*/**/*'):
        if not f.is_file() or f.suffix not in {'.c','.h','.cpp','.hpp','.py','.idl','.json'}:
            continue
        data[f.relative_to(root).as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
    return data
a,b=map(snapshot,sys.argv[1:3])
delta=sorted(k for k in a.keys() | b.keys() if a.get(k)!=b.get(k))
report=dict(control=sys.argv[1],trial=sys.argv[2],n_control=len(a),n_trial=len(b),
            differences=delta,sha256=a)
Path(sys.argv[3]).write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
if delta or len(a)<509: raise SystemExit(f'Unexpected generator outputs: {delta[:10]}')
print('PASS',len(a),'identical generated files')
