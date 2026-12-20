"""Run in isolated, new build directories only. All parameter edits affect disposable copies."""
from pathlib import Path
import sys, os, subprocess as sp, time, json, shutil, platform, hashlib
root=Path.cwd()
name,mode=sys.argv[1:3]
assert mode in ['stock','tuned']
assert name.isalnum()
wd=root/name
wd.mkdir()
shutil.copytree(root/'src',wd/'src',symlinks=True)
os.chdir(wd)
sdk=Path('src/S10_sdk_deploy')
if mode=='tuned':
    patch=str(root/('v14.patch' if name.startswith('old') else 'S10-build.patch'))
    probe=sp.run(['git','rev-parse','--show-toplevel'],capture_output=True,text=True)
    if probe.returncode==0:
        repo=Path(probe.stdout.strip()).resolve()
        prefix=wd.relative_to(repo).as_posix()
        sp.run(['git','-C',repo,'apply','--directory='+prefix,patch],check=True)
    else:
        sp.run(['git','apply',patch],check=True)
    assert Path('src/s10_control_core/CMakeLists.txt').is_file(), 'Patch not applied'
arch={'x86_64':'x86','aarch64':'arm'}[platform.machine()]
args=['colcon','build','--packages-up-to','s10_sdk_deploy','--cmake-args','-DBUILD_PLATFORM='+arch]
if os.getenv("V9_PROFILE") == "release":
    args.append('-DCMAKE_BUILD_TYPE=Release')
record=dict(arch=arch,distro=os.environ['ROS_DISTRO'],name=name,mode=mode,argv=args,
            cpus=sorted(os.sched_getaffinity(0)),flags={k:os.environ.get(k) for k in ['CCACHE_DISABLE','MAKEFLAGS','CMAKE_BUILD_PARALLEL_LEVEL','CXXFLAGS','CFLAGS','CMAKE_GENERATOR','V9_PROFILE','PYTHONHASHSEED']},
            compiler=sp.check_output(['g++','--version'],text=True).splitlines()[0])
record['patch_sha256']=hashlib.sha256(Path(patch).read_bytes()).hexdigest() if mode=='tuned' else None
def build(stage):
    with open(stage+'.log','w') as f:
        start=time.perf_counter()
        code=sp.call(args,stdout=f,stderr=sp.STDOUT)
        duration=time.perf_counter()-start
    print(name,stage,round(duration,3),flush=True)
    if code:
        print(Path(stage+'.log').read_text()[-1700:])
        sys.exit(code)
    exe=Path('install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy')
    linked=Path('build/s10_sdk_deploy/rl_deploy')
    assert exe.read_bytes()==linked.read_bytes(), 'installed executable differs from build'
    log=Path('log/latest_build/events.log')
    lines=[l for l in log.read_text().splitlines() if 'StdoutLine:' in l and any(s in l for s in ['Building ','Linking ','Finished ','Configuring done'])]
    Path(stage+'-events.txt').write_text('\n'.join(lines)+'\n')
    if mode=='tuned':
        for archive,loc in [('libs10_control.a',''),('libinterface.a','interface')]:
            assert (Path('build/s10_control_core')/loc/archive).read_bytes()==(Path('install/s10_control_core/lib')/archive).read_bytes()
    if stage=='full':
        record['probe_reused']=any('using matching CMake C++ probes' in l for l in log.read_text().splitlines())
        record['bindings_batch']=any('Generating ROSIDL typesupport (bindings)' in l for l in log.read_text().splitlines())
    record[stage]=dict(seconds=duration,rl_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),objects=sum('Building ' in l for l in lines))
    Path('metrics.json').write_text(json.dumps(record,indent=2))
build('full')
# Keep the installed default binary for the offline FSM comparison.
# The snapshot is taken between the two timed invocations on every side.
shutil.copy2('install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy','default-rl_deploy')
assert hashlib.sha256(Path('default-rl_deploy').read_bytes()).hexdigest()==record['full']['rl_sha256']
p=sdk/'run_policy'/('s10_policy_runner.hpp' if mode=='stock' else 'policy_gains.inc')
v=p.read_text()
for a,b in [('80, 80, 80, 0.', '81, 81, 81, 0.'),('2, 2, 2, 0.8','2.1, 2.1, 2.1, 0.8')]:
    assert v.count(a)==1
    v=v.replace(a,b)
p.write_text(v)
build('inc')
assert record['full']['rl_sha256']!=record['inc']['rl_sha256']
print('OK',record['full']['objects'],record['inc']['objects'])
