"""Capture declared paths once per pass. Never run commands supplied by a project."""
import fnmatch
import os
from pathlib import Path,PureWindowsPath
import subprocess
from common import content_sequence,digest,direct,gap,ordinary,require,shape,strings,text


def relative(s):
    require(not PureWindowsPath(text(s)).anchor and '..' not in PureWindowsPath(s).parts and ':' not in s,
            'Use a path inside the project')
    return s


def validate_tests(row):
    require(isinstance(row['tests'],list))
    strings([test['id'] for test in row['tests']])
    for test in row['tests']:
        shape(test,'id argv cwd')
        relative(test['cwd'])
        args=test['argv']
        require(type(args)==list and args and all(isinstance(x,str) and '\0' not in x for x in args))
        text(args[0])


def configurations(rows):
    require(isinstance(rows,list) and rows,'Declare configurations')
    names=strings([r['id'] for r in rows])
    for row in rows:
        shape(row,'id facts tests')
        require(isinstance(row['facts'],dict))
        for key,value in row['facts'].items():
            require(key in ('python_version','rust_edition','target','platform','features'))
            strings(value) if key=='features' else text(value)
        validate_tests(row)
    return set(names)


def validate_sources(plan):
    for item in plan['protected']:
        shape(item,'path kind provenance')
        relative(item['path'])
        text(item['provenance'])
        require(item['kind'] in ('external','history'))
    for item in plan['readable_external']:
        shape(item,'path provenance')
        text(item['provenance'])
        require(Path(text(item['path'])).is_absolute())
    for record in plan['embedded_prose']:
        shape(record,'path start_line end_line role')
        relative(record['path'])
        require(record['role'] in ('prompt','documentation'))
        a,b=record['start_line'],record['end_line']
        require(type(a)==type(b)==int and 0<a<=b)


def validate_plan(plan,root):
    shape(plan,'version maintained protected entrypoints configurations document_globs embedded_prose pointer_forms readable_external')
    require(type(plan['version']) is int and plan['version']==1,'Unsupported scope version')
    for key in plan.keys()-{'version'}:
        require(type(plan[key])==list,key+' must be an array')
    ids=configurations(plan['configurations'])
    require(plan['entrypoints'] and plan['maintained'],'Declare entrypoints and maintained files')
    for glob in strings(plan['maintained'])+strings(plan['document_globs']):
        relative(glob)
    require(set(strings(plan['pointer_forms']))<={'markdown-reference','file-hardlink'})
    for entry in plan['entrypoints']:
        shape(entry,'path kind configs')
        relative(entry['path'])
        require(entry['kind'] in ('executable','library','test','resource'))
        require(entry['configs'] and set(strings(entry['configs']))<=ids)
    validate_sources(plan)
    return plan


def matches(name,patterns):
    for pattern in patterns:
        pattern=pattern.replace('\\','/')
        if fnmatch.fnmatch(name,pattern) or (pattern.startswith('**/') and fnmatch.fnmatch(name,pattern[3:])):
            return True
    return False


def git_index(root):
    if not (root/'.git').is_dir():
        return None
    args=['git','--no-optional-locks','-c','core.fsmonitor=false','-c','core.hooksPath='+os.devnull,
          '-C',str(root),'ls-files','--stage','-z']
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    try:
        output=subprocess.run(args,check=True,env=env,capture_output=True,timeout=15).stdout
        entries={}
        for line in output.split(b'\0'):
            if not line:
                continue
            fields,path=line.split(b'\t',1)
            mode,oid,stage=fields.decode().split()
            if stage!='0':
                return None
            entries[path.decode()]=dict(mode=mode,oid=oid)
        return entries
    except (OSError,subprocess.SubprocessError,ValueError):
        return None


def describe(path,key,role):
    ordinary(path)
    info=path.stat()
    raw=path.read_bytes()
    final=path.stat()
    require(os.path.samestat(info,final) and info.st_mtime_ns==final.st_mtime_ns and info.st_size==len(raw),
            'File changed while capturing '+key)
    seq,ok=content_sequence(raw)
    return dict(path=key,role=role,size=len(raw),sha256=digest(raw),links=info.st_nlink,
                object_id=f'{info.st_dev}:{info.st_ino}',text_lines=len(seq) if ok else None),raw


def selected_file(root,path,protected,plan):
    key=path.relative_to(root).as_posix()
    role=next((kind for folder,kind in protected if path.is_relative_to(folder)),None)
    if role or matches(key,plan['maintained']):
        yield path,key,role or 'maintained'


def scan(root,plan):
    protected=[(root/item['path'],item['kind']) for item in plan['protected']]
    stack=[root]
    while stack:
        for path in sorted(stack.pop().iterdir()):
            if path.name=='.git':
                continue
            ordinary(path)
            if path.is_dir():
                stack.append(path)
                continue
            yield from selected_file(root,path,protected,plan)


def check_declared(root,plan,rows,external,issues):
    known={v['path'] for v in rows}
    for entry in plan['entrypoints']+plan['embedded_prose']:
        if entry['path'] not in known:
            issues.append(gap(31,entry['path'],'Declared source missing'))
    for row in plan['protected']:
        if not direct(root/row['path']).exists():
            issues.append(gap(27,row['path'],'Protected path missing'))
    for spec in plan['readable_external']:
        p=direct(spec['path'])
        if p.is_file():
            external.append(describe(p,str(p),'external')[0])
        else:
            issues.append(gap(27,str(p),'Missing readable external file'))


def capture(root,mode,plan,contents=None):
    root=direct(root)
    require(root.is_dir() and mode in ('python','rust','mixed'),'Invalid project or mode')
    validate_plan(plan,root)
    rows,external,issues=[],[],[]
    index=git_index(root)
    if index is None:
        issues.append(gap(31,'@project','Git index unavailable or unresolved'))
    for path,key,role in scan(root,plan):
        info,raw=describe(path,key,role)
        rows.append(info)
        if contents is not None and role=='maintained':
            contents[key]=raw
    check_declared(root,plan,rows,external,issues)
    snapshot=dict(root=str(root),mode=mode,configuration=plan,files=rows,external=external,index=index)
    return snapshot,digest(snapshot),issues
