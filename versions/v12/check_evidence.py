"""Check published hashes and recalculate all ratios. Python 3.9+, stdlib only."""
from pathlib import Path
from statistics import median
import hashlib, json, zipfile

def check(ok, what):
    if not ok:
        raise SystemExit("FAILED " + str(what))

root = Path(__file__).resolve().parent
manifest = (root / 'SHA256SUMS').read_text().splitlines()
for line in manifest:
    h, name = line.split('  ',1)
    f = (root/name).resolve()
    check(f.is_relative_to(root) and hashlib.sha256(f.read_bytes()).hexdigest()==h, name)
with zipfile.ZipFile(root/'evidence.zip') as z:
    check(z.testzip() is None, "archive")
    check(len(set(z.namelist())) == len(z.namelist()), 'duplicate files')
    def data(name):
        return z.read('evidence/'+name)
    def load(name):
        return json.loads(data(name))
    def log(name, marker):
        check(marker in data(name).decode(), name)
    check(load('release.json')['patch']==hashlib.sha256((root/'S10-build.patch').read_bytes()).hexdigest(), 'patch')
    verdict = load('checks/verdict.json')
    m = {}
    for n in ('1','2','3'):
        for group in ('ref','old','opt'):
            tag = group+n
            row = load('pairs/'+tag+'/metrics.json')
            m[tag] = row
            check(row['name']==tag and row['cpus']==[0,1,2,3],tag)
            check(row['flags']['CCACHE_DISABLE']=='1' and row['flags']['CMAKE_BUILD_PARALLEL_LEVEL']=='4',tag)
            check(row['full']['objects'] > 0 and row['inc']['objects']==1,tag)
            check(row['full']['rl_sha256']!=row['inc']['rl_sha256'],tag)
            log('pairs/'+tag+'/inc-events.txt','main.cpp.o' if group=='ref' else 'policy_gains.cpp.o')
            for key in ('argv','compiler','distro','arch','flags','cpus'):
                check(row[key]==m['ref1'][key],tag+' '+key)
        check(load('checks/payload'+n+'.json')['status']=='PASS', 'dependencies')
        inputs = load('checks/inputs'+n+'.json')
        check(inputs['status']=='PASS' and inputs['rosidl_count']==213,'sources')
        a = load('checks/audit'+n+'.json')
        check(a['groups']==dict(failures=0,review=1,incomplete=0),'audit')
        r, = a['review']
        check(r['check']=='install.added' and len(r['items'])==31 and all(x.startswith('s10_control_core/') for x in r['items']), 'install tree')
        g = load('checks/generated'+n+'.json')
        check(g['n_control']==g['n_trial']==560 and not g['differences'], 'generated')
        check(len(load('checks/ast'+n+'.json')['files'])==21, 'IDL')
    for stage in ('full','inc'):
        ref,old,new = [[m[k+i][stage]['seconds'] for i in '123'] for k in ('ref','old','opt')]
        ratio=median(new)/median(ref)
        check(abs(verdict[stage]['ratio_of_medians']-ratio)<1e-12,stage)
        for j in range(3):
            check(verdict[stage]['raw'][j][:2]==[ref[j],new[j]],stage)
        print(f'{stage}: stock {median(ref):.4f}s, V11 {median(old):.4f}s, V12 {median(new):.4f}s, V12/stock {ratio:.3%}')
    for tag in ('diagRef','diagV12'):
        check(load('concurrency/'+tag+'-diagnostic.json')['observed_peak']==4,tag)
    for test in ('controller6','publisher4','verify4','stats4','transport4','extra4','gains4'):
        log('checks/probes/'+test+'.log','PASS')
    log('checks/probes/controller6.log','PASS heartbeat')
    log('checks/probes/gains4.log','PASS distinct')
    log('checks/repair.log','PASS changed message')
    log('delivery.log','PASS archive, default gains, clean build, fallback and compiler count checks')
    for folder, left,right in [('wire','ref','opt'),('cpp','ref1','opt1')]:
        a,b=[load(folder+'/'+i+'.json') for i in (left,right)]
        check(len(a)==66 and a==b,folder)
    log('qemu/evidence/run.log','PASS heartbeat')
    print(f'PASS {len(manifest)} files, {len(z.namelist())} evidence members. Offline checks only.')
