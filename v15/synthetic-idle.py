"""Host-only harness for a throwaway, disconnected Docker workspace with no devices.
No keys or state transitions are requested. All process output stays in the container.
"""
from pathlib import Path
import os,sys,subprocess as sp,signal,time,math,pty,json
if not __debug__ or not Path('/.dockerenv').exists() or {x.name for x in Path('/sys/class/net').iterdir()}!={'lo'}:
    raise SystemExit('Offline Docker only')
assert os.environ.get('S10_SYNTHETIC_ONLY')=='1' and os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')=='LOCALHOST'
assert not any(Path(f).exists() for f in ('/dev/input','/dev/ttyUSB0','/dev/ttyACM0','/run/docker.sock'))
import rclpy
from rclpy.qos import QoSProfile,ReliabilityPolicy
from drdds.msg import JointsData, ImuData, BatteryData, BatteryDataValue, JointsDataCmd
profile=sys.argv[1]
assert profile in ('reliable','best_effort')
rclpy.init()
n=rclpy.create_node('loopback_s10_feedback_test')
q=QoSProfile(depth=10,reliability=(ReliabilityPolicy.BEST_EFFORT if profile=='best_effort' else ReliabilityPolicy.RELIABLE))
pub=n.create_publisher(JointsData,'/JOINTS_DATA',q)
ip=n.create_publisher(ImuData,'/IMU_DATA',q)
bp=n.create_publisher(BatteryData,'/BATTERY_DATA',10)
j=JointsData();imu=ImuData();bat=BatteryData()
bat.data=[BatteryDataValue(),BatteryDataValue()]
for b in bat.data:b.battery_level=80
# Synthetic idle, matching simulator sensor units and raw encoders.
imu.data.acc_z=9.81
direction=(1,1,-1,1,1,-1,1,-1,-1,1,-1,1,-1,-1,1,-1)
offset=(-35,-145,156,0,35,-145,156,0,-35,145,-156,0,35,145,-156,0)
for v in j.data.joints_data:v.status_word=1
cnt=[]
def sink(msg):
    assert len(msg.data.joints_data)==16
    for v in msg.data.joints_data:
        assert all(math.isfinite(z) for z in (v.kp,v.kd,v.position,v.velocity,v.torque))
    cnt.append(time.monotonic())
n.create_subscription(JointsDataCmd,'/JOINTS_CMD',sink,10)
assert n.count_publishers('/JOINTS_CMD')==0
assert n.count_subscribers('/JOINTS_CMD')==1
master,slave=pty.openpty()
binary=Path('install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy').resolve(strict=True)
assert Path.cwd() in binary.parents and binary.is_file()
p=sp.Popen([binary],stdin=slave,stdout=sys.stdout,stderr=sys.stderr)
start=time.monotonic()
matched=0
try:
    it=0
    while time.monotonic()-start < 9 and p.poll() is None:
        it+=1
        now=n.get_clock().now().to_msg()
        imu.header.stamp=now
        j.header.stamp=now
        for k,v in enumerate(j.data.joints_data):
            v.position=(math.sin(it*0.01)*0.001-math.radians(offset[k]))*direction[k]
        pub.publish(j);ip.publish(imu);bp.publish(bat)
        rclpy.spin_once(n,timeout_sec=0.002)
        if pub.get_subscription_count()==ip.get_subscription_count()==1: matched+=1
        time.sleep(.003)
        if matched>300 and len(cnt)>120: break
    assert p.poll() is None and matched>50 and len(cnt)>50, (p.poll(),matched,len(cnt))
    print('Synthetic feedback received by both subscriptions, output samples:',len(cnt),'profile',profile,flush=True)
    p.send_signal(signal.SIGINT)
    code=p.wait(timeout=8)
    print('SIGINT exit status',code,flush=True)
    assert code==0
    print('PASS installed binary, idle synthetic feedback and SIGINT',profile,flush=True)
finally:
    if p.poll() is None:
        p.kill()
        p.wait()
    os.close(master);os.close(slave)
    n.destroy_node()
    rclpy.shutdown()
