"""Cross-read non-default CDR payloads between isolated ROS workspaces."""
from pathlib import Path
import sys,json,base64
from importlib import import_module
from rosidl_parser.definition import NamespacedType, BasicType, Array, AbstractSequence, AbstractString
from rclpy.serialization import serialize_message,deserialize_message
import drdds.msg,drdds.srv
if not __debug__:raise SystemExit("Assertions required")
if len(sys.argv)!=3:raise SystemExit("wire10.py write|check fixture.json")
mode,fixture=sys.argv[1],Path(sys.argv[2])
assert mode in ('write','check')
src=Path.cwd()
for mod in (drdds.msg,drdds.srv):
    assert Path(mod.__file__).resolve().is_relative_to(src/'install/drdds'),mod.__file__
def make(t,j):
    if isinstance(t,NamespacedType):
        kind=getattr(import_module('.'.join(t.namespaces)),t.name)
        return fill(kind(),j)
    if isinstance(t,BasicType):
        ty=t.typename
        if ty=='boolean':return bool(j%2)
        if ty in ['double','float']:return (-1 if j%2 else 1)*(j%29+1)/16.
        if ty.startswith(('int','uint')):return (-1 if ty.startswith('int') else 1)*(j%61+1)
    if isinstance(t,Array):return [make(t.value_type,j+7*i) for i in range(t.size)]
    if isinstance(t,AbstractSequence):return [make(t.value_type,j+11*i) for i in range(min(3,getattr(t,'maximum_size',3)))]
    if isinstance(t,AbstractString):return 's10-复测-'+str(j)
    raise TypeError(t)
def fill(msg,j):
    for k,(field,t) in enumerate(zip(msg.get_fields_and_field_types(),msg.SLOT_TYPES,strict=True)):
        setattr(msg,field,make(t,j+k+1))
    return msg
wire={} if mode=='write' else json.loads(fixture.read_text())
seen=set()
for cat in ['msg','srv']:
    for f in sorted((src/'src/drdds'/cat).glob('*.'+cat)):
        cls=getattr(import_module('drdds.'+cat),f.stem)
        for kind in ([cls] if cat=='msg' else [cls.Request,cls.Response]):
            for seed in [7,18,37]:
                key=f.stem+'.'+kind.__name__+'-'+str(seed)
                x=fill(kind(),seed)
                assert key not in seen and x!=kind()
                seen.add(key)
                if mode=='write':wire[key]=base64.b64encode(serialize_message(x)).decode()
                y=deserialize_message(base64.b64decode(wire[key]),kind)
                assert x==y,key
assert len(seen)==66 and seen==set(wire)
if mode=='write':
    with fixture.open('x') as out:json.dump(wire,out,sort_keys=True)
print('PASS',mode,src.name,fixture.name,'66 non-default CDR messages, including nested arrays, strings and service payloads')
