"""Run an installed S10 program on isolated synthetic ROS topics with a private PTY."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import pty
import re
import signal
import subprocess as sp
import sys
import time

def require(cond, detail):
    if not cond:
        raise RuntimeError(detail)

def check_sandbox():
    require(__debug__ and Path('/.dockerenv').is_file(), 'Dedicated Docker-only test')
    require({f.name for f in Path('/sys/class/net').iterdir()} == {'lo'}, 'Network must be disabled')
    require(os.getenv('S10_SYNTHETIC_ONLY')=='1' and os.getenv('ROS_AUTOMATIC_DISCOVERY_RANGE')=='LOCALHOST','Synthetic localhost test only')
    require(not any(Path(d).exists() for d in ['/dev/input','/dev/bus/usb','/dev/ttyUSB0','/dev/ttyACM0','/run/docker.sock']), 'No devices allowed')
    require(os.getenv('ROS_DOMAIN_ID') in {'181','182','183','184'}, 'Use the test domain')

def file_id(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def close(x,y):
    return math.isclose(x,y,abs_tol=2e-5,rel_tol=1e-6)

def compare(out):
    data={k:json.loads((out/(k+'.json')).read_text()) for k in ('stock-full','stock-inc','tuned-full','tuned-inc')}
    report={}
    for mode in ('full','inc'):
        a,b=[data[role+'-'+mode] for role in ('stock','tuned')]
        require(a['transitions']==b['transitions'], 'transition mismatch')
        # First 12 steady policy outputs correspond to the same 12 ONNX steps,
        # independently of startup time and of sensor timestamp progress.
        x,y=[d['steady'] for d in (a,b)]
        require(len(x)==len(y)==12,'number of steady samples')
        diff=[abs(f-g) for a1,b1 in zip(x,y,strict=True)
              for a2,b2 in zip(a1,b1,strict=True) for f,g in zip(a2,b2,strict=True)]
        require(len(diff)==960 and max(diff)<=1e-5, ('output mismatch',mode,max(diff)))
        report[mode]={'fields':len(diff),'peak_error':max(diff)}
        print('PASS installed FSM',mode,len(diff),'fields, peak error',max(diff))
    for role in ('stock','tuned'):
        a,b=[data[role+'-'+mode] for mode in ('full','inc')]
        require(a['binary_sha256']!=b['binary_sha256'], 'same executable after edit')
        require(a['model_sha256']==b['model_sha256']==data['stock-full']['model_sha256'], 'model changed')
        for va,vb in zip(a['steady'],b['steady'],strict=True):
            for i,(q,r) in enumerate(zip(va,vb,strict=True)):
                require(all(close(f,g) for f,g in zip(q[2:],r[2:],strict=True)), 'non-gain field changed')
                require((close(r[0]-q[0],1) and close(r[1]-q[1],0.1)) if i%4!=3 else (q[:2]==r[:2]),'wrong gain change')
    report['sequence']=data['stock-full']['transitions']
    report['scope']='Synthetic idle, transitions, fixed-input ONNX outputs, exit. No physics, hardware or control timing certification.'
    (out/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS one ONNX model, 16 joints, programmed kp/kd and unchanged other fields')
    print('PASS FSM transitions:',report['sequence'])

def run(role,mode,out):
    check_sandbox()
    import rclpy
    from rclpy.qos import QoSProfile,ReliabilityPolicy
    import drdds.msg
    from drdds.msg import JointsData,ImuData,BatteryData,BatteryDataValue,JointsDataCmd
    root=Path.cwd().resolve()
    name=role+'-'+mode
    require(Path(drdds.msg.__file__).resolve().is_relative_to(root/'install/drdds'), 'wrong message module')
    exe=Path('default-rl_deploy' if mode=='full' else 'install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy').resolve(strict=True)
    meta=json.loads(Path('metrics.json').read_text())
    require(root in exe.parents and meta['mode']==role and file_id(exe)==meta[mode]['rl_sha256'], 'wrong binary')
    model=file_id(root/'src/S10_sdk_deploy/policy/policy.onnx')
    rclpy.init()
    node=rclpy.create_node('s10_isolated_fixture')
    qos=QoSProfile(depth=10,reliability=ReliabilityPolicy.RELIABLE)
    jp=node.create_publisher(JointsData,'/JOINTS_DATA',qos)
    ip=node.create_publisher(ImuData,'/IMU_DATA',qos)
    bp=node.create_publisher(BatteryData,'/BATTERY_DATA',qos)
    js=JointsData()
    imu=ImuData()
    bat=BatteryData()
    bat.data=[BatteryDataValue(),BatteryDataValue()]
    for b in bat.data:b.battery_level=80
    imu.data.acc_z=9.81
    # Convert fixed simulated observations to the stock simulator's encoder convention.
    direction=(1,1,-1,1,1,-1,1,-1,-1,1,-1,1,-1,-1,1,-1)
    offset=(-35,-145,156,0,35,-145,156,0,-35,145,-156,0,35,145,-156,0)
    nominal=(.05,-.35,.65,0,-.05,-.35,.65,0,.05,.35,-.65,0,-.05,.35,-.65,0)
    frames=[]
    def sink(msg):
        rows=msg.data.joints_data
        require(len(rows)==16,'bad command length')
        if any(v.control_word!=4 for v in rows):
            require(not frames, 'non-control frame after idle')
            return
        v=[[z.kp,z.kd,z.position,z.velocity,z.torque] for z in rows]
        require(all(math.isfinite(x) for row in v for x in row),'nonfinite output')
        require(all(close(v[i][0],0) for i in (3,7,11,15)), 'wheel kp')
        frames.append(v)
    sub=node.create_subscription(JointsDataCmd,'/JOINTS_CMD',sink,100)
    require(node.count_publishers('/JOINTS_CMD')==0 and node.count_subscribers('/JOINTS_CMD')==1, 'isolated domain required')
    def no_peers():
        require(node.count_publishers('/JOINTS_CMD')==1 and node.count_subscribers('/JOINTS_CMD')==1 and
                all(v.get_subscription_count()==1 for v in [ip,jp,bp]), 'expected only the test child and synthetic fixtures')
    kp,kd=(80.,2.) if mode=='full' else (81.,2.1)
    def gain(v,p,d,w):
        return all(close(r[0],p if i%4!=3 else 0) and close(r[1],d if i%4!=3 else w) for i,r in enumerate(v))
    def still(v):return all(close(row[3],0.) and close(row[4],0.) for row in v)
    def idle(v):return gain(v,0,0,0) and still(v)
    def stand(v):return gain(v,120.,2.,1.) and still(v)
    def damping(v):return gain(v,0.,2.,1.) and still(v)
    def policy(v):return gain(v,kp,kd,.8)
    def ramp(v):return close(v[0][1],1.5*kd) and close(v[3][1],1.2) and 0 < v[0][0]<kp
    master,slave=pty.openpty()
    stage='start'
    logfile=out/(name+'.log')
    clock0=time.monotonic()
    stable=False
    summary=[]
    with logfile.open('xb') as log:
        child=sp.Popen([exe],stdin=slave,stdout=log,stderr=sp.STDOUT)
        def tick():
            require(child.poll() is None, ('child died',stage,child.poll()))
            elapsed=time.monotonic()-clock0
            # Timestamp-driven stand/lie/damping curves use a 3x simulated clock.
            # The real executable's timers, inference loop and safety checks stay untouched.
            ns=int((100+elapsed*3.)*1e9)
            for msg in (imu,js):
                msg.header.stamp.sec=ns//1000000000
                msg.header.stamp.nanosec=ns%1000000000
            for i,j in enumerate(js.data.joints_data):
                j.status_word=1
                q=nominal[i]+(0 if stable else .0008*math.sin(ns*1e-8))
                j.position=(q-math.radians(offset[i]))*direction[i]
            jp.publish(js);ip.publish(imu);bp.publish(bat)
            rclpy.spin_once(node,timeout_sec=0.002)
            time.sleep(.0015)
        def expect(label,fn,count,timeout):
            nonlocal stage
            stage=label
            begin=len(frames)
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                tick()
                if len(frames)>=begin+count and all(fn(x) for x in frames[-count:]):
                    summary.append([label,begin,len(frames)])
                    return frames[-count:]
            raise RuntimeError((stage,'timeout',len(frames),frames[-1][:4] if frames else 'no commands'))
        def key(letter):
            no_peers()
            require(letter in (b'z',b'c',b'x',b'r'), 'test input')
            require(os.write(master,letter)==1,'PTY short write')
        try:
            expect('idle',idle,30,12)
            stable=True
            expect('idle-fixed',idle,15,3)
            key(b'z')
            expect('stand-first-stage',lambda v:gain(v,120.,2.,0.),4,4)
            expect('stand-stable',stand,10,6)
            key(b'c')
            expect('policy-ramp',ramp,5,4)
            steady=expect('policy-steady',policy,12,12)
            require(steady[0]!=steady[-1], 'no policy evolution')
            key(b'x')
            expect('lie-down',lambda v:gain(v,120.,2.,1.) and not still(v),5,4)
            expect('lie-damping',damping,5,4)
            expect('lie-settled',idle,8,4)
            key(b'z')
            expect('stand-again',stand,10,6)
            key(b'c')
            expect('policy-reentered',ramp,8,4)
            key(b'r')
            expect('joint-damping',damping,8,4)
            expect('back-to-idle',idle,12,5)
            stage='SIGINT'
            child.send_signal(signal.SIGINT)
            require(child.wait(timeout=6)==0, ('exit',child.returncode))
        except BaseException:
            print('FAIL',name,stage,'child log tail:',logfile.read_text(errors='replace')[-1800:],file=sys.stderr)
            raise
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            os.close(master);os.close(slave)
            node.destroy_node()
            rclpy.shutdown()
    text=logfile.read_text(errors='replace')
    actual=re.findall(r'(\w+) -+> (\w+)',text)
    path='idle_state standup_state rl_control liedown_state standup_state rl_control joint_damping idle_state'.split()
    require(actual==list(zip(path,path[1:])), ('state transition trace',actual))
    require('[KEYBOARD] Stopped.' in text and all(t not in text for t in ('error code','warning =====','[ERROR]','Error occurred!','driver status error','error policy','terminate called')),'unexpected diagnostic')
    record=dict(binary_sha256=file_id(exe),model_sha256=model,role=role,mode=mode,
                trace=summary,transitions=path,total_commands=len(frames),exit_status=child.returncode,
                fields=['kp','kd','position','velocity','torque'],steady=steady)
    (out/(name+'.json')).write_text(json.dumps(record,indent=2)+'\n')
    print('PASS FSM',name,'states',len(path),'commands',len(frames),'gains',kp,kd,'wheel',0,.8,'SIGINT',child.returncode)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('output',type=Path)
    ap.add_argument('role',choices=('stock','tuned','compare'))
    ap.add_argument('mode',nargs='?',choices=('full','inc'))
    args=ap.parse_args()
    if args.role=='compare':compare(args.output)
    else:run(args.role,args.mode,args.output)

