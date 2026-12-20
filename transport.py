"""Offline integration probe. Run only with our own trusted CMake build in a private Docker container."""
from pathlib import Path
import os,sys,shlex,subprocess as sp
assert len(sys.argv)==3
if not Path('/.dockerenv').exists() or {p.name for p in Path('/sys/class/net').iterdir()}!={'lo'}:
    sys.exit('Use a separate Docker container with --network=none, private IPC and no devices.')
env=dict(os.environ,MI9_PRIVATE_PROBE='1',ROS_DOMAIN_ID='91',ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST')
for name in ('ROS_STATIC_PEERS','FASTDDS_DEFAULT_PROFILES_FILE','FASTRTPS_DEFAULT_PROFILES_FILE'):
    env.pop(name,None)
for folder,cand in [(sys.argv[1],False),(sys.argv[2],True)]:
    w=Path(folder).resolve()
    b=w/'build/s10_sdk_deploy'
    src=Path(__file__).with_name('transport.cpp').resolve()
    target='s10_main_object' if cand else 'rl_deploy'
    t=(w/'build/s10_control_core' if cand else b)/'CMakeFiles'/(target+'.dir')
    flags=[]
    for line in (t/'flags.make').read_text().splitlines():
        if line.startswith(('CXX_DEFINES = ','CXX_INCLUDES = ','CXX_FLAGS = ')):
            flags.extend(shlex.split(line.split(' = ',1)[1]))
    link=shlex.split((b/'CMakeFiles/rl_deploy.dir/link.txt').read_text())
    libs=link[link.index('-o')+2:]
    if cand:
        assert any(s.endswith('/libs10_control.a') for s in libs)
        print('Testing installed core archive',flush=True)
    probe=w/'replay/transport-test'
    probe.parent.mkdir(exist_ok=True)
    print('BUILD private test',folder,flush=True)
    sp.run([link[0],*flags,'-Wl,--disable-new-dtags',src,'-o',probe,*libs],cwd=b,check=True)
    env_run={**env,'LD_LIBRARY_PATH':str(w/'install/drdds/lib')+':'+env.get('LD_LIBRARY_PATH','')}
    sp.run([probe],cwd=b,env=env_run,check=True,timeout=20)
print('PASS original and split communication tests in isolation')
