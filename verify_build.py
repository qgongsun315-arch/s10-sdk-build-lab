"""Check that separately scheduled object files really appear in their consumers."""
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
def normalize(path, folder):
    return path.read_text().replace(str(folder),'<workspace>').split()
def log_sha(tokens):
    return hashlib.sha256('\0'.join(tokens).encode()).hexdigest()
for i in '123':
    old=root/'previous'/('old'+i)
    new=root/('opt'+i)
    ref=root/('ref'+i)
    report={}
    for what in ['flags.make','link.txt']:
        rel='build/s10_sdk_deploy/CMakeFiles/rl_deploy.dir/'+what
        before=normalize(old/rel,old)
        after=normalize(new/rel,new)
        if before!=after:
            raise RuntimeError(f'Changed V7 executable build command: {what}')
        report[what]=dict(identical=True,token_count=len(after),normalized_digest=log_sha(after))
    maps=json.loads((root/('inputs'+i+'.json')).read_text())['redirects']
    checks=[]
    for obj,target in sorted(maps.items()):
        if Path(obj).is_absolute() or '..' in Path(obj).parts:
            raise ValueError(obj)
        dirname=Path(obj).parts[1]
        if dirname!=target+'_compile.dir':raise ValueError(target)
        x=normalize(ref/'build/drdds/CMakeFiles'/(target+'.dir')/'flags.make',ref)
        y=normalize(new/'build/drdds/CMakeFiles'/dirname/'flags.make',new)
        link=normalize(new/'build/drdds/CMakeFiles'/(target+'.dir')/'link.txt',new)
        if x!=y or link.count(obj)!=1 or not (new/'build/drdds'/obj).is_file():
            raise RuntimeError(f'Target check failed: {obj}')
        checks.append(dict(object=obj,library=target,flags_sha256=log_sha(y),link_occurrences=1))
    if len(set(maps.values()))!=6:raise ValueError('Missing object library')
    report['consumers']=checks
    report['status']='PASS'
    (root/('linked'+i+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS',i,len(checks),'object-to-library links, unchanged V7 executable flags and link command')
