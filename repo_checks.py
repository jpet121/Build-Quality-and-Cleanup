"""Compare distinct content objects, validate references and inspect the staged tree."""
from collections import Counter,defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
import hashlib
import os
from urllib.parse import unquote,urlsplit
from common import content_sequence,digest,gap,issue,require,review,strict_json
from text_checks import LINK


def similarity(a,b):
    n,m = len(a),len(b)
    if 5*min(n,m)<=2*(n+m) or set(a).isdisjoint(b):
        return 0
    if n>m:
        a,b=b,a
    if b[:len(a)]==a or b[-len(a):]==a:
        return 2*len(a)/(m+n)
    matcher = SequenceMatcher(None,a,b,autojunk=False)
    if matcher.quick_ratio()<=.8:
        return 0
    return max(matcher.ratio(),SequenceMatcher(None,b,a,autojunk=False).ratio())


def comparison_data(objects,snapshot,source):
    data={}
    for item in objects.values():
        key=item['path']
        raw=(Path(snapshot['root'])/key).read_bytes() if source is None else source[key]
        require(digest(raw)==item['sha256'],'Input changed during comparison')
        seq,ok=content_sequence(raw)
        data[key]=(raw,seq if ok else None)
    return data


def near_content(objects,snapshot,source=None):
    """Read each distinct maintained object once. Verify any independent disk reads."""
    data=comparison_data(objects,snapshot,source)
    findings=[]
    for a,b in combinations(data,2):
        first,x=data[a]
        second,y=data[b]
        if first==second:
            continue
        if x is None or y is None:
            x,y=first,second
        ratio=similarity(x,y)
        if ratio>.8:
            findings.append(issue(13,b,ratio,.8,'Near-duplicate of '+a,locator=a))
    return findings


def check_aliases(snapshot,data,row,aliases,issues):
    path=row['path']
    if len(aliases)!=row['links'] or set(aliases)-data.keys():
        issues.append(gap(14,path,'Unknown or protected alias'))
    if len(aliases)>1:
        if 'file-hardlink' not in snapshot['configuration']['pointer_forms']:
            issues.append(gap(14,path,'Hard links not selected'))
        issues.append(review(14,path,aliases,'Verify hard link consumers and permissions'))


def compare_content(snapshot,data,issues,stats):
    paths=defaultdict(list)
    objects={}
    for item in snapshot['files']:
        paths[item['object_id']].append(item['path'])
        if item['path'] in data:
            objects[item['object_id']]=item
    seen={}
    excess=0
    for ident,row in objects.items():
        path=row['path']
        aliases=paths[ident]
        check_aliases(snapshot,data,row,aliases,issues)
        original=seen.setdefault(row['sha256'],path)
        if original!=path:
            require(data[path]==data[original],'Digest disagreement')
            issues.append(issue(12,path,original,'one object','Exact duplicate content'))
            excess+=row['size']
    near=near_content(objects,snapshot,data)
    issues.extend(near)
    stats.update(exact_duplicate_bytes=excess,content_objects=len(objects),near_duplicate_pairs=len(near),
                 physical_source_bytes=sum(v['size'] for v in objects.values()))


def collect_links(root,name,raw,allowed,edges,issues,forms):
    for n,match in enumerate(LINK.finditer(raw.decode(errors='replace'))):
        url=urlsplit(match[2].strip('<>'))
        if url.scheme or not url.path:
            continue
        key=os.path.normcase(os.path.abspath(root/Path(name).parent/unquote(url.path)))
        if 'markdown-reference' not in forms:
            issues.append(gap(14,name,'Markdown pointer form not selected'))
        if key in allowed:
            edges[name].add(allowed[key])
            continue
        if not any(k.startswith(key+os.sep) for k in allowed):
            issues.append(issue(14,name,match[2],'selected file','Broken or outside reference',locator=f'link:{n}'))


def references(snapshot,data,issues):
    root=Path(snapshot['root'])
    allowed={os.path.normcase(str(root/r['path'])):r['path'] for r in snapshot['files']}
    allowed.update({os.path.normcase(r['path']):r['path'] for r in snapshot['external']})
    edges=defaultdict(set)
    for name,raw in data.items():
        if not name.lower().endswith(('.md','.markdown')):
            continue
        collect_links(root,name,raw,allowed,edges,issues,snapshot['configuration']['pointer_forms'])
    return edges


def check_cycles(edges,issues):
    done=set()
    stack=[(start,()) for start in sorted(edges,reverse=True)]
    while stack:
        node,trail=stack.pop()
        if node in trail:
            issues.append(issue(14,node,'reference cycle','acyclic links','Reference cycle',
                                locator=' -> '.join(trail+(node,))))
            continue
        if node not in done:
            done.add(node)
            stack.extend((dest,trail+(node,)) for dest in sorted(edges.get(node,())))


def graph(snapshot,data,issues):
    edges=references(snapshot,data,issues)
    check_cycles(edges,issues)
    reachable=set()
    queue=[r['path'] for r in snapshot['configuration']['entrypoints']]
    while queue:
        path=queue.pop()
        if path not in reachable:
            reachable.add(path)
            queue.extend(edges.get(path,()))
    for path in data:
        depth=path.count('/')
        if depth>3:
            issues.append(issue(15,path,depth,3,'Containing directory depth'))
        if path in edges:
            issues.append(review(14,path,sorted(edges[path]),'Verify links and actual consumers'))
        if path not in reachable:
            issues.append(review(16,path,'No declared direct route','Trace imports, resources, packaging and dynamic registration'))


def exhaust(key):
    if '__pycache__' in Path(key).parts or key.endswith('.pyc'):
        return 17
    if key.endswith('.log'):
        return 18
    if Path(key).match('DBG-*.json'):
        return 19


def compare_index(path,raw,oid,issues):
    blob=b'blob '+str(len(raw)).encode()+b'\0'+raw
    value=hashlib.new('sha256' if len(oid)==64 else 'sha1',blob).hexdigest()
    if oid!=value:
        issues.append(gap(30,path,'Git index differs from tested bytes'))


def staged(snapshot,data,issues,stats):
    index=snapshot['index'] or {}
    known={r['path'] for r in snapshot['files']}
    observed=sorted(filter(exhaust,data.keys()-index.keys()))
    for path in sorted(index):
        rule=exhaust(path)
        if rule:
            issues.append(issue(rule,path,'indexed','absent from index','Remove indexed artifacts after preservation'))
        if path in data:
            compare_index(path,data[path],index[path]['oid'],issues)
        elif path not in known:
            issues.append(gap(30,path,'Index entry outside selected working tree'))
    stats['untracked_observations']=observed


def debug_batch(raw,stream):
    if not stream:
        return [strict_json(raw)]
    rows=[strict_json(line) for line in raw.splitlines() if line.strip()]
    if any(isinstance(row,dict) and 'run_id' in row for row in rows):
        return rows
    return []


def debug_run(rows):
    for row in rows:
        require(isinstance(row,dict) and isinstance(row.get('run_id'),str) and row['run_id'])
    require(len({row['run_id'] for row in rows})==1)
    return rows[0]['run_id']


def linked_records(name,raw,stream):
    batch=debug_batch(raw,stream)
    if not batch:
        return []
    run=debug_run(batch)
    return [dict(path=name,run=run,value=row) for row in batch]


def debug_records(data,issues):
    records=[]
    for name,raw in data.items():
        tracked=exhaust(name)==19
        if not tracked and not name.lower().endswith('.jsonl'):
            continue
        stream=name.endswith('.jsonl')
        try:
            records.extend(linked_records(name,raw,stream))
        except (ValueError,UnicodeError,TypeError):
            if tracked or stream and b'run_id' in raw:
                issues.append(gap(19,name,'Unverified debug data or run association'))
    return records


def inspect_repository(snapshot,data,issues,stats):
    compare_content(snapshot,data,issues,stats)
    graph(snapshot,data,issues)
    staged(snapshot,data,issues,stats)
    stats['debug_records']=debug_records(data,issues)
    if stats['debug_records']:
        issues.append(review(19,'@project',stats['debug_records'],'Verify lossless identities and run provenance'))
