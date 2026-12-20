#!/usr/bin/env python3
"""Offline S10 build inventory comparator. Python >=3.8, GNU readelf and nm.
Never runs either workspace's programs. Exit 0: no blocker, 1: missing or
incompatible artifacts, 2: incomplete evidence or tooling error. Compare
workspaces with the same architecture, ROS version, install layout and options.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SO = re.compile(r'\.so(?:\.[0-9]+)*$')
VOLATILE = {'.pyc', '.pyo'}
INTERFACES = {'.msg', '.srv', '.idl', '.action'}
HEADERS = {'.h', '.hpp', '.hh', '.hxx', '.inc', '.inl', '.ipp'}


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def files(root):
    if not root.is_dir():
        raise ValueError('Directory missing: ' + str(root))
    def walk(folder, seen):
        resolved = folder.resolve()
        if resolved in seen:
            raise ValueError('Symlink cycle: ' + str(folder))
        for f in sorted(folder.iterdir()):
            if f.is_dir():
                yield from walk(f, seen | {resolved})
            elif f.is_file() or f.is_symlink():
                yield f.relative_to(root).as_posix(), f
    return dict(walk(root, set()))


def run(*cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, errors='replace', timeout=90, env=dict(os.environ, LC_ALL='C'))
    if p.returncode:
        raise RuntimeError(p.stderr[:400] or 'Tool failed: ' + cmd[0])
    return p.stdout


def elf(path, is_so):
    out = run('readelf', '-W', '-h', '-d', str(path))
    meta = {}
    for field in ('Class', 'Machine', 'Data', 'Type'):
        found = re.search(r'^\s*' + field + r':\s*(.*)$', out, re.M)
        if not found:
            raise ValueError('Missing ELF field: ' + field)
        meta[field] = found.group(1).strip()
    for field in ('NEEDED', 'SONAME', 'RUNPATH', 'RPATH'):
        meta[field] = sorted(re.findall(r'\(' + field + r'\).*?\[(.*?)\]', out))
    if is_so:
        symbols = {}
        for line in run('nm', '-D', '--defined-only', '--format=posix', str(path)).splitlines():
            parts = line.split()
            if len(parts) >= 2:
                symbols[parts[0]] = parts[1]
        meta['exports'] = symbols
    return meta


def inventory(root):
    base = root.resolve()
    if not (base/'build').is_dir():
        raise ValueError('No build directory under ' + str(root))
    sdk = base/'src/S10_sdk_deploy'
    sources = files(sdk/'third_party')
    models = files(sdk/'policy')
    msg = {n:p for n,p in files(base/'src/drdds').items() if p.suffix in INTERFACES}
    installed = files(base/'install')
    def hashed(items):
        return {n:sha(p) if p.is_file() else None for n,p in items.items()}
    state = dict(third_party=hashed(sources), policy=hashed(models), interfaces=hashed(msg),
                 install=sorted(installed), headers={}, elf={}, broken=[], non_executable=[],
                 tools_errors=[], links={})
    for n,p in installed.items():
        if not p.is_file():
            state['broken'].append(n)
            continue
        if p.is_symlink():
            state['links'][n] = os.readlink(p).replace(str(base), '$WS')
        if p.suffix in HEADERS | INTERFACES:
            state['headers'][n] = sha(p)
        if p.name != 'rl_deploy' and not SO.search(n):
            continue
        if p.name == 'rl_deploy' and not (p.stat().st_mode & 0o111):
            state['non_executable'].append(n)
        try:
            entry = elf(p, p.name != 'rl_deploy')
            for name in ('RPATH','RUNPATH'):
                entry[name] = [v.replace(str(base),'$WS') for v in entry[name]]
            state['elf'][n] = entry
        except (ValueError, OSError, subprocess.SubprocessError, RuntimeError) as ex:
            state['tools_errors'].append([n,str(ex)])
    state['counts'] = {k:len(state[k]) for k in ('third_party','policy','interfaces','install','headers','elf')}
    state['counts']['libraries'] = sum(bool(SO.search(n)) for n in state['elf'])
    state['counts']['exports'] = sum(len(e.get('exports',{})) for e in state['elf'].values())
    return state


def compare(a,b):
    errors, warnings, incomplete = [], [], []
    def add(bucket, kind, paths):
        if paths:
            bucket.append(dict(check=kind, items=sorted(paths)))
    for side, obj in [('original',a), ('candidate',b)]:
        add(incomplete,side+'.inspection',obj['tools_errors'])
        add(incomplete,side+'.broken_sources',[n for k in ('interfaces','third_party','policy') for n,h in obj[k].items() if not h])
        add(errors if side=='candidate' else incomplete,side+'.broken_install',obj['broken'])
        add(errors if side=='candidate' else incomplete,side+'.execute_bit',obj['non_executable'])
    for k in ('third_party','interfaces','policy','install'):
        if not a[k]:
            add(incomplete,'original.empty',[k])
        left,right=set(a[k]),set(b[k])
        missing=left-right
        if k=='install':
            cache={n for n in missing if Path(n).suffix in VOLATILE or '__pycache__' in Path(n).parts}
            add(warnings,'install.cache_missing',cache)
            missing-=cache
        add(errors,k+'.missing',missing)
        add(warnings,k+'.added',right-left)
        if k!='install':
            modified={n for n in left&right if a[k][n]!=b[k][n]}
            if k=='policy':
                add(errors,'policy.model_modified',{n for n in modified if n.endswith(('.onnx','.xml','.bin'))})
                modified={n for n in modified if not n.endswith(('.onnx','.xml','.bin'))}
            add(warnings if k=='policy' else errors,k+'.modified',modified)
    if not any(Path(n).name=='rl_deploy' for n in a['elf']):
        add(incomplete,'original.no_executable',['rl_deploy'])
    if not any('drdds' in n and 'typesupport' in n for n in a['elf']):
        add(incomplete,'original.no_typesupport',['drdds'])
    if not any('drdds' in n and e.get('exports') for n,e in a['elf'].items()):
        add(incomplete,'original.no_exports',['drdds'])
    add(warnings,'install.headers_changed',{n for n in a['headers'].keys() & b['headers'].keys() if a['headers'][n]!=b['headers'][n]})
    add(warnings,'install.link_changed',{n for n in a['links'].keys() | b['links'].keys() if n in a['install'] and n in b['install'] and a['links'].get(n)!=b['links'].get(n)})
    for n in sorted(a['elf'].keys() & b['elf'].keys()):
        old,new = a['elf'][n],b['elf'][n]
        for field in ('Class','Data','Machine','Type','SONAME','NEEDED','RPATH','RUNPATH'):
            if old[field]!=new[field]:
                bucket=errors if field in ('Class','Data','Machine','SONAME') else warnings
                bucket.append(dict(check='elf.'+field,path=n,before=old[field],after=new[field]))
        x,y=old.get('exports',{}),new.get('exports',{})
        add(errors,n+'.exports_missing',x.keys()-y.keys())
        add(warnings,n+'.exports_added',y.keys()-x.keys())
        add(warnings,n+'.symbol_kind_changed',{k for k in x.keys()&y.keys() if x[k]!=y[k]})
    return errors,warnings,incomplete


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('original',type=Path)
    ap.add_argument('candidate',type=Path)
    ap.add_argument('--json',type=Path,default=Path('s10-audit.json'))
    args=ap.parse_args()
    report={'scope':'Static file, ABI-surface and dependency check only. Does not measure build timing, prove build coverage or verify runtime behavior.'}
    try:
        if args.original.resolve()==args.candidate.resolve():
            raise ValueError('Use two distinct workspaces')
        a,b=inventory(args.original),inventory(args.candidate)
        errors,warnings,incomplete=compare(a,b)
        report.update(original=a,candidate=b,failures=errors,review=warnings,incomplete=incomplete)
        for label,obj in [('baseline',a),('candidate',b)]:
            print(label,' '.join(f'{k}={v}' for k,v in obj['counts'].items()))
    except (ValueError, OSError, RuntimeError) as ex:
        report.update(failures=[],review=[],incomplete=[dict(check='input',reason=str(ex))])
    status=2 if report['incomplete'] else 1 if report['failures'] else 0
    report['status']='INCOMPLETE' if status==2 else 'FAIL' if status==1 else 'REVIEW' if report['review'] else 'PASS'
    report['groups']={k:len(report[k]) for k in ('failures','review','incomplete')}
    print(report['status'],report['groups'])
    for k in report['groups']:
        for row in report[k][:4]:
            print(' ',k,row['check'],row.get('path',row.get('reason','')),len(row.get('items',[])) or '')
    args.json.write_text(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    print('Report:',args.json)
    return status


if __name__=='__main__':
    sys.exit(main())
