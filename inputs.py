"""Coverage of source files in the GCC dependency files of our colcon builds."""
from pathlib import Path
import collections, hashlib, json, re, sys
def inventory(folder):
    root=Path(folder).resolve()
    items=collections.Counter()
    sdk=set()
    flags={}
    for package in ('drdds','s10_sdk_deploy','s10_control_core'):
        b=root/'build'/package
        for f in sorted(b.rglob('*.o.d')):
            body=f.read_text().replace('\\\n',' ')
            target=next(part[:-4] for part in f.parts if part.endswith('.dir'))
            for word in body.split():
                if not word.endswith(('.cpp','.cc','.c','.cxx')): continue
                if package=='drdds' and '/build/drdds/rosidl_' in word:
                    items[(target,word.split('/build/drdds/')[1])]+=1
                if '/src/S10_sdk_deploy/' in word:
                    sdk.add(word.split('/src/S10_sdk_deploy/')[1])
        for f in sorted(b.rglob('flags.make')):
            lines=sorted(l for l in f.read_text().splitlines() if re.match(r'C(XX)?_FLAGS =',l))
            flags[package+'/'+f.parent.name]=lines
    return items,sdk,flags
a,aa,af=inventory(sys.argv[1])
b,bb,bf=inventory(sys.argv[2])
assert a and aa and af
assert a==b,(a-b,b-a)
assert not aa-bb,aa-bb
for k,v in af.items():
    newkey=k if k in bf else k.replace('s10_sdk_deploy/','s10_control_core/')
    assert bf.get(newkey)==v,(k,newkey,v,bf.get(newkey))
assert af['s10_sdk_deploy/rl_deploy.dir']==bf['s10_control_core/s10_main_object.dir']==bf['s10_control_core/s10_front.dir']
assert all(v==1 for v in a.values())
w=Path(sys.argv[2])
private=w/'build/s10_control_core/private_include/drdds/msg'
public=w/'build/drdds/rosidl_generator_cpp/drdds/msg'
copies=sorted(x.relative_to(private).as_posix() for x in private.rglob('*.hpp'))
assert len(copies)==66,len(copies)
for file in copies:
    assert (private/file).read_bytes()==(public/file).read_bytes(),file
report=dict(private_header_checks=copies,rosidl_inputs_by_target=collections.Counter(target for target,file in a),
    original_sdk_sources=sorted(aa),added_sdk_sources=sorted(bb-aa),
    rosidl_count=len(a),raw_flags=bf,rosidl_coverage=sorted(a),status='PASS')
Path(sys.argv[3]).write_text(json.dumps(report,indent=2)+'\n')
print('PASS',*sys.argv[1:3],len(a),'ROSIDL inputs,',len(aa),'original SDK sources,',len(bb-aa),'added sources; flags match')
