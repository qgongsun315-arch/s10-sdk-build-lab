"""Check toolchain parity, identical installation universe except added local core, and clean source provenance."""
import sys, json, hashlib, re, os, subprocess as sp
from pathlib import Path
a,b=map(lambda x:Path(x).resolve(),sys.argv[1:3])
report=json.loads(Path(sys.argv[3]).read_text())
assert report['groups']==dict(failures=0,review=1,incomplete=0)
r=report['review'][0]
assert r['check']=='install.added' and len(r['items'])==31 and all(i.startswith('s10_control_core/') for i in r['items'])
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def config(f):
    rows={}
    for line in f.read_text().splitlines():
        if not line or line.startswith(('#','//')) or '=' not in line:continue
        key,v=line.split('=',1); key=key.split(':',1)[0]
        if key in ('CMAKE_GENERATOR','CMAKE_MAKE_PROGRAM','CMAKE_CXX_FLAGS','CMAKE_C_FLAGS','CMAKE_CXX_FLAGS_RELEASE','CMAKE_CXX_COMPILER','BUILD_PLATFORM','CMAKE_BUILD_TYPE'):
            rows[key]=v
    return rows
def record(w):
    tree={d.name:config(d/'CMakeCache.txt') for d in (w/'build').iterdir() if (d/'CMakeCache.txt').is_file()}
    exe=w/'install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy'
    assert sha(exe)==sha(w/'build/s10_sdk_deploy/rl_deploy')
    assert sha(exe)==json.loads((w/'metrics.json').read_text())['inc']['rl_sha256']
    assert (w/'src/S10_sdk_deploy/policy/policy.onnx').is_file()
    dyn=sp.check_output(['readelf','-d',exe],text=True)
    libs=sp.check_output(['ldd',exe],cwd='/',text=True)
    assert 'not found' not in libs and 'libonnxruntime' in libs and 'libdrdds__rosidl_typesupport_cpp' in libs
    info=w/'install/drdds'
    sources=list(info.rglob('SOURCES.txt'))
    assert len(sources)==1 and 'drdds/msg/_imu_data.py' in sources[0].read_text()
    return dict(toolchain=tree,hash=sha(exe),needed=re.findall(r'Shared library: \[(.*?)\]',dyn),runtime_search_paths=[x.split('[')[-1].split(']')[0].replace(str(w),'$WS') for x in dyn.splitlines() if 'RPATH' in x or 'RUNPATH' in x],egg_info_sources=sha(sources[0]),libraries=libs.replace(str(w),'$WS'))
u,v=record(a),record(b)
for k in ('needed','runtime_search_paths','egg_info_sources'):assert u[k]==v[k],k
for pkg,flags in u['toolchain'].items():
    other=v['toolchain'][pkg]
    for key,val in flags.items():
        if key=='CMAKE_C_FLAGS' and pkg=='s10_sdk_deploy' and key not in other:continue
        assert other.get(key)==val,(pkg,key,val,other.get(key))
for tool in (u,v):
    assert tool['toolchain']['s10_sdk_deploy']['CMAKE_BUILD_TYPE'] in ('','Release')
    for pkg,info in tool['toolchain'].items():
        assert info['CMAKE_GENERATOR']=='Unix Makefiles'
        assert '-O3' in info['CMAKE_CXX_FLAGS_RELEASE']
for name in ('libs10_control.a','libinterface.a'):
    base=b/'build/s10_control_core'
    if name=='libinterface.a':base/='interface'
    assert sha(base/name)==sha(b/'install/s10_control_core/lib'/name)
with open(sys.argv[4],'x') as f:json.dump(dict(original=u,candidate=v,status='PASS'),f,indent=2)
print('PASS same toolchain, runtime paths, direct dependencies, package metadata, installed executable and control archives')

