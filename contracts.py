"""Freeze original duties independently of later edits and file classification."""
from collections import Counter,defaultdict
from pathlib import Path
from common import digest,issue,review
from scope import matches


def content_group(name,plan):
    p=Path(name)
    if p.suffix.lower() in ('.py','.rs'):
        if p.name.startswith('test_') or 'tests' in p.parts:
            return 'tests'
        for entry in plan['entrypoints']:
            if (entry['kind'],entry['path'])==('test',name):
                return 'tests'
        return 'implementation'
    if p.suffix.lower() in ('.txt','.md','.markdown') or matches(name,plan['document_globs']):
        return 'docs'
    return 'other'


def measure_groups(snapshot):
    groups={k:dict(bytes=0,lines=0,files=0) for k in ('implementation','tests','docs','other')}
    for item in snapshot['files']:
        if item['role']=='maintained':
            row=groups[content_group(item['path'],snapshot['configuration'])]
            row['bytes']+=item['size']
            row['lines']+=item['text_lines'] or 0
            row['files']+=1
    return dict(groups=groups,bytes=sum(x['bytes'] for x in groups.values()))


def compare_snapshots(original,candidate):
    left,right=map(measure_groups,(original,candidate))
    net=right['bytes']-left['bytes']
    status='unchanged' if left==right else 'not_reduced'
    reductions=[]
    for group in ('implementation','docs'):
        a,b=left['groups'][group],right['groups'][group]
        if a['files'] or b['files']:
            reductions.append(a['bytes']>b['bytes'])
    if net<0 and reductions and all(reductions):
        status='eligible'
    return dict(status=status,baseline=left,after=right,net_bytes=net)


def check_roles(current,original,key,old,new,problems):
    other={v['path']:v for v in current[key]}
    for item in original[key]:
        name=item['path']
        if item['role']!='maintained':
            if other.get(name)!=item:
                problems.append(issue(27,name,'changed','preserved identity','Protected file changed'))
        elif name in other and content_group(name,old)!=content_group(name,new):
            problems.append(issue(35,name,'relabeled','frozen classification','Category changed','conflict'))


def preserved_sources(current,original):
    problems=[]
    old=original['configuration']
    new=current['configuration']
    for k in ('protected','readable_external','configurations','maintained','document_globs','pointer_forms'):
        if old[k]!=new[k]:
            problems.append(issue(27,'@project',k,'fixed scope','Scope changed','conflict'))
    for key in ('files','external'):
        check_roles(current,original,key,old,new,problems)
    return problems


def preserve_debug(stats,baseline,issues):
    records=baseline.get('debug_records',[])
    counts=Counter(digest(v['value']) for v in stats['debug_records'])
    for row in records:
        key=digest(row['value'])
        if counts[key]:
            counts[key]-=1
        else:
            issues.append(issue(19,row['path'],key,'original value','Lost or modified debug record'))
    locations=defaultdict(set)
    for row in stats['debug_records']:
        locations[row['run']].add(row['path'])
    for run,paths in locations.items():
        if len(paths)>1 or not next(iter(paths)).endswith('.jsonl'):
            issues.append(issue(19,'@project',sorted(paths),'one JSONL per run','Debug stream fragmented',locator=run))


def preserve_contracts(stats,baseline,issues):
    old=baseline['assertions']
    current=Counter((v['path'],v.get('fingerprint',v['id'])) for v in stats['assertions'])
    for row in old:
        token=row['path'],row.get('fingerprint',row['id'])
        if current[token]:
            current[token]-=1
            continue
        rule=11 if row['kind']=='requirement' else 33 if row['path'].lower().endswith('.rs') else 10
        issues.append(issue(rule,row['path'],row['id'],'original obligation','Missing or changed original assertion',
                            'conflict',locator=row['id']))
    preserve_debug(stats,baseline,issues)
