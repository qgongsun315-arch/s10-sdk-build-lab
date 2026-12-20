"""Use the full original link closure for the actual policy and parser archive members."""
from pathlib import Path
import hashlib, os, subprocess as sp,sys
from ninja_probes import extract
if not __debug__ or not Path('/.dockerenv').exists() or {p.name for p in Path('/sys/class/net').iterdir()}!={'lo'}:
    raise SystemExit('Use a network-isolated Docker container with assertions enabled')
ref,w=map(lambda p:Path(p).resolve(),sys.argv[1:])
d=w/'src/S10_sdk_deploy'
kit=Path(__file__).resolve().parent
build,gcc,flags,libs=extract(w,True)
gain=build/'CMakeFiles/rl_deploy.dir/run_policy/policy_gains.cpp.o'
env=dict(os.environ,LD_LIBRARY_PATH=str(w/'install/drdds/lib')+':'+os.getenv('LD_LIBRARY_PATH',''))
for name in ['factory','json']:
    exe=w/'replay'/(name+'-test')
    sp.run([gcc,*flags,kit/(name+'_probe.cpp'),gain,'-o',exe,*libs],cwd=build,check=True,timeout=150)
    if name=='factory':
        buf=sp.check_output([exe,d/'policy/policy.onnx','edited'],env=env,cwd=build,timeout=90)
        # The four-way control object also contains the upstream global
        # StateBase::msfb_ initializer. Preserve its output, accepting only
        # its known single line, then compare every byte of all 14,400 values.
        (w/'replay/factory.raw').write_bytes(buf)
        header=b"Motion State Feedback\n"
        if buf.startswith(header):
            print('Observed upstream feedback initializer before the numeric stream')
            buf=buf[len(header):]
        assert len(buf.splitlines())==2880 and len(buf.split())==14400
        assert buf==(ref/'replay/actions.txt').read_bytes()
        (w/'replay/factory.txt').write_bytes(buf)
        print('PASS compiled factory and gains objects: outputs match original',hashlib.sha256(buf).hexdigest())
    else:
        sp.run([exe],env=env,cwd=build,check=True,timeout=30)

