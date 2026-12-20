"""Compile one probe from actual build flags; only synthetic, remapped loopback topics."""
from pathlib import Path
import os, subprocess as sp, sys
from make_probes import extract
if not __debug__ or not Path('/.dockerenv').exists() or {p.name for p in Path('/sys/class/net').iterdir()}!={'lo'}:
    raise SystemExit('Use a dedicated Docker container with network disabled')
w=Path(sys.argv[1]).resolve()
mode=sys.argv[2]
assert mode in ('stock','v12','v15')
build,cc,flags,libs=extract(w,mode!='stock')
exe=w/'qos-test'
if mode!='stock':
    libs=[build/'CMakeFiles/rl_deploy.dir/run_policy/policy_gains.cpp.o',*libs]
sp.run([cc,*flags,Path(__file__).resolve().with_name('transport.cpp'),'-o',exe,*libs],cwd=build,check=True)
env=dict(os.environ,MI9_PRIVATE_PROBE='1',ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST',
         LD_LIBRARY_PATH=str(w/'install/drdds/lib')+':'+os.getenv('LD_LIBRARY_PATH',''))
for k in ['ROS_LOCALHOST_ONLY','ROS_STATIC_PEERS','FASTDDS_DEFAULT_PROFILES_FILE','FASTRTPS_DEFAULT_PROFILES_FILE','S10_SENSOR_QOS']:
    env.pop(k,None)
cases=[('default','reliable'),('default','negative')]
if mode=='v15':
    cases=[('default',k) for k in ['both','reliable','joint','imu']]+[('reliable','reliable'),('reliable','negative'),('best_effort','both')]
for i,(q,p) in enumerate(cases):
    e=dict(env,ROS_DOMAIN_ID=str(145+i),S10_TEST_PUBLISHERS=p)
    if q!='default': e['S10_SENSOR_QOS']=q
    print('CASE',mode,q,p,flush=True)
    result=sp.run([exe],cwd=build,env=e,stdout=sp.PIPE,stderr=sp.STDOUT,text=True,timeout=25)
    print(result.stdout,flush=True)
    result.check_returncode()
    assert 'publishers='+p in result.stdout
    assert ('PASS negative control:' if p=='negative' else 'PASS frame 2 IMU battery 16 joints') in result.stdout
print('PASS',mode,'QoS cases',len(cases))
