"""Compare default and distinct per-joint gain values in additional offline probes."""
from pathlib import Path
import hashlib, platform, subprocess as sp, os, sys, shutil
arch={'x86_64':'x86','aarch64':'arm'}[platform.machine()]
assert len(sys.argv)==3
hashes=set()
for mode, kp, kd in [('default','80, 80, 80, 0.', '2, 2, 2, 0.8'),
                     ('distinct','81, 79, 83, 0.', '2.1, 1.9, 2.3, 0.8')]:
    results=[]
    for role,work in zip(['stock','tuned'],sys.argv[1:]):
        w=Path(work).resolve()
        d=w/'src/S10_sdk_deploy'
        r=d/'run_policy'
        alt=w/'replay'/mode
        alt.mkdir(parents=True,exist_ok=True)
        ort=d/'third_party/onnxruntime'/arch
        flags=['-std=gnu++17','-O3','-DNDEBUG','-w','-fPIC']
        for inc in [alt,d/'include/types',d/'include/utils',r,d/'third_party/eigen',ort/'include']:
            flags.append('-I'+str(inc))
        for filename in ['s10_policy_runner.hpp']+(['policy_gains.hpp','policy_gains.inc','policy_gains.cpp'] if role=='tuned' else []):
            shutil.copyfile(r/filename,alt/filename)
        cfg=alt/('policy_gains.inc' if role=='tuned' else 's10_policy_runner.hpp')
        text=cfg.read_text()
        for a,b in [('81, 81, 81, 0.',kp),('2.1, 2.1, 2.1, 0.8',kd)]:
            assert text.count(a)==1
            text=text.replace(a,b)
        cfg.write_text(text)
        if role=='tuned':
            flags+=['-DS10_SEPARATE_POLICY_GAINS',alt/'policy_gains.cpp']
        sp.run(['g++',*flags,'verify.cpp','-L'+str(ort/'lib'),'-lonnxruntime','-pthread','-o',alt/'probe'],check=True)
        env=dict(os.environ,LD_LIBRARY_PATH=str(ort/'lib')+':'+os.environ.get('LD_LIBRARY_PATH',''))
        data=sp.check_output([alt/'probe',d/'policy/policy.onnx',mode],env=env)
        assert len(data.splitlines())==180*16 and len(data.split())==14400
        (alt/'actions.txt').write_bytes(data)
        results.append(data)
        print(mode,role,hashlib.sha256(data).hexdigest(),flush=True)
    assert results[0]==results[1]
    hashes.add(hashlib.sha256(results[0]).hexdigest())
    print('PASS',mode,'180 steps x 16 joints x 5 values')
assert len(hashes)==2
