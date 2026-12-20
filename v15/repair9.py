"""Extra negative/repair tests. Fresh disposable tuned workspace only, no device commands."""
import sys, os, subprocess as sp, json, hashlib, time, platform
from pathlib import Path
assert not sys.flags.optimize
wd=Path(sys.argv[1]).resolve()
dest=Path(sys.argv[2]).resolve()
assert not wd.exists() and not dest.exists()
dest.mkdir()
assert Path('/.dockerenv').is_file()
assert {p.name for p in Path('/sys/class/net').iterdir()}=={'lo'}
args=['colcon','build','--packages-up-to','s10_sdk_deploy','--cmake-args','-DBUILD_PLATFORM='+{'x86_64':'x86','aarch64':'arm'}[platform.machine()]]
if os.environ.get('V9_PROFILE')=='release':args.append('-DCMAKE_BUILD_TYPE=Release')
import shutil
shutil.copytree('src',wd/'src',symlinks=True)
sp.run(['git','apply',Path('S10-build.patch').resolve()],cwd=wd,check=True)
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def build(stage):
    with open(dest/(stage+'.log'),'x') as f:
        sp.run(args,cwd=wd,stdout=f,stderr=sp.STDOUT,check=True)
    s=(wd/'log/latest_build/events.log').read_text()
    closed=[l for l in s.splitlines() if 'StdoutLine:' in l and any(x in l for x in ('Building ','Linking ','Generating ','egg-info/PKG-INFO'))]
    (dest/(stage+'.events')).write_text('\n'.join(closed)+'\n')
    return '\n'.join(closed)
build('clean')
exe=wd/'install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy'
core=wd/'install/s10_control_core/lib/libs10_control.a'
for a in (exe,core):assert a.is_file()
assert 'Building ' not in build('unchanged')
stamp=wd/'build/drdds/ament_cmake_python/drdds/drdds.egg-info/PKG-INFO'
old=sha(stamp)
stamp.rename(wd/'retained-PKG-INFO')
build('repack')
assert sha(stamp)==old
print('PASS unchanged build and missing package metadata recovery')
# A genuine field addition in a nested interface must track through both
# public and private header generation and all the way to a new executable.
private=wd/'build/s10_control_core/private_include/drdds/msg'
public=wd/'build/drdds/rosidl_generator_cpp/drdds/msg'
pair=[d/'detail/joint_data__struct.hpp' for d in (private,public)]
assert sha(pair[0])==sha(pair[1])
before=sha(pair[0])
original_core=sha(core)
src=wd/'src/drdds/msg/JointData.msg'
old_content=src.read_bytes()
src.write_bytes(old_content+b'\nuint32 s10_test_counter\n')
build('message_change')
assert sha(pair[0])==sha(pair[1])!=before
assert original_core!=sha(core)
for h in private.rglob('*.hpp'):assert h.read_bytes()==(public/h.relative_to(private)).read_bytes()
assert sha(core)==sha(wd/'build/s10_control_core/libs10_control.a')
assert sha(exe)==sha(wd/'build/s10_sdk_deploy/rl_deploy')
print('PASS changed message, regenerated matching private and public headers, refreshed core and installed artifacts')

# A missing secondary generated C++ output must rebuild even when the message
# inputs and the primary output are unchanged. Keep the originals for audit.
for i,path in enumerate([public/'detail/joints_data__struct.hpp',wd/'build/drdds/rosidl_typesupport_fastrtps_cpp/drdds/msg/detail/dds_fastrtps/joints_data__type_support.cpp']):
    orig=sha(path)
    path.rename(wd/('retained-secondary-'+str(i)))
    build('secondary'+str(i))
    assert path.is_file() and sha(path)==orig
    print('PASS recovered secondary output',path.name)

mod=wd/'build/drdds/rosidl_generator_py/drdds/msg/_joints_data.py'
expected=sha(mod)
mod.rename(wd/'retained-secondary-python')
build('recover_py')
assert mod.is_file() and sha(mod)==expected
assert sha(next((wd/'install/drdds').rglob('msg/_joints_data.py')))==expected
print('PASS restored missing Python binding and verified installation')
