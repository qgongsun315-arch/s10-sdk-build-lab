"""Walk the actual parser intermediate and compare to the unmodified Jazzy parser in an independent process."""
from pathlib import Path
from rosidl_parser import parser as idl
import sys, lark, hashlib, json
w=Path(sys.argv[1])/'build/drdds'
memo=w/'drdds_tools/drdds-input-trees.json'
fingerprint,trees=json.loads(memo.read_text())
assert fingerprint==[lark.__version__,idl.grammar,Path(idl.__file__).read_text(encoding='utf-8')]
def shape(node):
    if isinstance(node,lark.Token):
        return [0,node.type,str(node)]
    if isinstance(node,lark.Tree):
        return [1,shape(node.data),[shape(c) for c in node.children]]
    return [2,node]
def recorded(node):
    if node[0]==0:
        return node[:3]
    if node[0]==1:
        return [1,recorded(node[1]),[recorded(c) for c in node[2]]]
    return node
result={}
for f in sorted((w/'rosidl_adapter/drdds').rglob('*.idl')):
    src=f.read_text(encoding='utf-8')
    ast=shape(idl.get_ast_from_idl_string(src))
    assert src in trees and ast==recorded(trees[src]),f
    result[f.name]=hashlib.sha256(json.dumps(ast,separators=(',',':')).encode()).hexdigest()
assert len(result)==21
Path(sys.argv[2]).write_text(json.dumps(dict(files=result,lark=lark.__version__,status='PASS'),indent=2)+'\n')
print('PASS',len(result),'IDL syntax trees equal in structure and token types/values')
