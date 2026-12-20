"""Check the packaged measurements and offline comparisons without ROS or a robot."""
import json,sys,hashlib,statistics,math
from pathlib import Path
base=Path(__file__).resolve().parent
def read(path):
    return Path(path).read_text(encoding='utf-8')
def check_bench(d,n,expected):
    e=d
    rows=[json.loads(read(x)) for x in e.glob('*/metrics.json')]
    assert len(rows)==6
    for r in rows:
        assert r['cpus']==list(range(n))
        assert r['flags']=={'CCACHE_DISABLE':'1','MAKEFLAGS':'-j'+str(n),'CMAKE_BUILD_PARALLEL_LEVEL':str(n)}
        assert r['full']['objects']==(219 if r['mode']=='stock' else expected)
        assert r['full']['rl_sha256']!=r['inc']['rl_sha256']
        assert r['inc']['objects']==1
        assert r['argv']==rows[0]['argv'] and r['compiler']==rows[0]['compiler']
        assert '-O3' in read(e/r['name']/'main-flags.txt')
        events=read(e/r['name']/'inc-events.txt')
        assert ('policy_gains.cpp.o' if r['mode']=='tuned' else 'main.cpp.o') in events
    for stage,limit in [('full',0.2),('inc',0.1)]:
        groups=[[r[stage]['seconds'] for r in rows if r['mode']==m] for m in ('stock','tuned')]
        assert all(len(g)==3 for g in groups)
        a,b=map(statistics.median,groups)
        msg=f'{stage}: {a:.3f}s -> {b:.3f}s; ratio {b/a:.2%}; speedup {a/b:.2f}x; allowed {a*limit:.3f}s; '+('PASS' if b<=limit*a else 'FAIL')
        assert msg in read(e/'verdict.txt')
        print(n,'workers',msg)
    for category in ('inputs','audit'):
        logs=list(e.glob(category+'*.json'))
        assert len(logs)==3
        for log in logs:
            data=json.loads(read(log))
            if category=='inputs':
                assert data['status']=='PASS' and len(data['private_header_checks'])==66
                assert data['rosidl_count']==213 and len(data['original_sdk_sources'])==6
            else:
                assert data['status']=='REVIEW'
                assert data['groups']=={'failures':0,'review':1,'incomplete':0}
                entry=data['review'][0]
                assert entry['check']=='install.added' and len(entry['items'])==31
                assert all(n.startswith('s10_control_core/') for n in entry['items'])
                for k,v in data['original']['counts'].items():
                    assert data['candidate']['counts'][k]==v+(31 if k=='install' else 0)
    for idx in '123':
        f=e/(f'generated{idx}.json' if expected!=35 else f'genN{idx}.json')
        g=json.loads(read(f))
        assert g['n_control']==g['n_trial']==len(g['sha256'])==560 and not g['differences']
    if n==16:
        assert 'PASS original and parallel publisher checks' in read(e/'publisher4.log')
        assert 'PASS original and split communication tests in isolation' in read(e/'transport4.log')
        assert 'PASS compiled factory' in read(e/'extra4.log')
        assert '180 x 16 x 5 values match exactly' in read(e/'verify4.log')
        return
    stats=read(e/'stats4.log')
    assert all(stats.count(f'PASS statistics={i} depth=10 payloads=1')==2 for i in (0,1))
    assert read(e/'publisher4.log').count('PASS private remap, one synthetic frame, payload equality, publisher teardown')==2
    assert 'PASS original and split communication tests in isolation' in read(e/'transport4.log')
    extra=read(e/'extra4.log')
    assert 'PASS compiled factory' in extra and 'PASS controller JSON:' in extra
    if expected==35: return
    replay=read(e/'verify4.log')+read(e/'gains4.log')
    assert replay.count('22 ROS message/service payloads round-tripped')==2
    actions=list(e.glob('actions-*.txt'))
    assert len(actions)==3
    unique=set()
    for a in actions:
        digest=hashlib.sha256(a.read_bytes()).hexdigest()
        assert replay.count(digest)==2
        values=read(a).split()
        assert len(values)==14400 and all(math.isfinite(float.fromhex(v)) for v in values)
        unique.add(digest)
    assert len(unique)==3
    t=read(e/'transport4.log')
    assert t.count('PASS frame 1 ')==2 and t.count('PASS frame 2 ')==2
    assert 'PASS original and split communication tests in isolation' in t
    print('PASS packaged evidence:',d.name)
if __name__=='__main__':
    if not __debug__: sys.exit('Run with assertions enabled')
    check_bench(base/'evidence',8,29)
    if (base/'evidence/first-candidate').exists():
        check_bench(base/'evidence/first-candidate',8,35)
    assert hashlib.sha256((base/'evidence/actions-after.txt').read_bytes()).hexdigest() in read(base/'evidence/extra4.log')
    print('PASS timing records, compilation inputs, generated files, ROS, model replay and JSON')

    for i in '123':
        r=json.loads(read(base/'evidence'/f'syntax{i}.json'))
        assert r['status']=='PASS' and len(r['files'])==21
    assert read(base/'evidence/controller6.log').count('PASS 11 state/key cases')==2
    print('PASS parser parity and gamepad state checks')

    for i in '123':
        curr=read(base/'evidence'/('opt'+i)/'full.log')
        prev=read(base/'evidence/previous'/('old'+i)/'full.log')
        assert 'warning:' not in curr and 'CMake Warning:' not in curr
        assert 'warning:' not in prev
    for tag in ['peakRef','peakTrial']:
        record=json.loads(read(base/'evidence/diagnostic'/(tag+'-diagnostic.json')))
        assert 0 < record['observed_peak'] <= record['budget']==8
    print('PASS diagnostic logs and sampled compiler slots')

    for i in '123':
        info=json.loads(read(base/'evidence'/f'linked{i}.json'))
        assert info['status']=='PASS'
        assert info['link.txt']['identical'] and info['flags.make']['identical']
        assert len(info['consumers'])==7 and all(x['link_occurrences']==1 for x in info['consumers'])
    print('PASS compile flags and link membership')
    check_bench(base/'evidence/scale16',16,29)
    for i in '123':
        folder=base/'evidence/scale16'
        ast=json.loads(read(folder/f'syntax{i}.json'))
        assert ast['status']=='PASS' and len(ast['files'])==21
        assert 'warning:' not in read(folder/('opt'+i)/'full.log')
    print('PASS additional 16-worker comparison')
