"""Build a complete description of one observed tree before looking at testimony."""
from pathlib import Path
from common import gap,review,digest
from scope import capture,matches
from repo_checks import inspect_repository
from text_checks import measure
from code_checks import inspect_code,obligation


def embedded_sections(name,source,plan,issues,sections):
    for item in plan['embedded_prose']:
        if item['path']==name:
            a,b=item['start_line'],item['end_line']
            lines=source.splitlines()
            if b>len(lines):
                issues.append(gap(31,name,'Declared prose extends past end'))
            sections.append((a,'\n'.join(lines[a-1:b])))


def record_requirements(name,source,stats,issues):
    rows=[obligation(name,'requirement',n,line.strip()) for n,line in enumerate(source.splitlines(),1) if line.strip()]
    stats['assertions'].extend(rows)
    issues.append(review(11,name,rows,'Preserve each governing clause and acceptance obligation'))


def inspect(name,raw,snap,issues,stats):
    plan=snap['configuration']
    p=Path(name)
    code=p.suffix.lower() in ('.rs','.py')
    doc=p.suffix.lower() in ('.md','.markdown','.txt') or matches(name,plan['document_globs'])
    issues.append(review(34,name,dict(sha256=digest(raw)),'Verify behavior, purpose and source meaning'))
    try:
        source=raw.decode('utf-8-sig')
    except UnicodeError:
        if code or doc:
            issues.append(gap(31,name,'Unrecognized source encoding'))
        return
    sections=inspect_code(name,source,snap,issues,stats) if code else []
    if doc:
        sections.append((1,source))
    embedded_sections(name,source,plan,issues,sections)
    measure(name,sections,issues,stats)
    if p.name.lower()=='requirements.md':
        record_requirements(name,source,stats,issues)


def assess(root,mode,plan):
    data={}
    snap,key,issues=capture(root,mode,plan,data)
    stats=dict(files=len(data),bytes=sum(map(len,data.values())),prose_units=0,max_sentence_words=0,
               assertions=[],function_measurements=[],max_nesting=0,max_complexity=0,max_function_lines=0)
    for name,raw in data.items():
        inspect(name,raw,snap,issues,stats)
    stats['functions']=len(stats['function_measurements'])
    inspect_repository(snap,data,issues,stats)
    issues.append(review(27,'@project',dict(files=list(data),protected=plan['protected']),'Confirm file roles, preserved locations and scope'))
    issues.append(review(35,'@project','classification and substantive changes','Exclude cosmetic savings or relocated responsibilities'))
    if capture(root,mode,plan)[1]!=key:
        issues.append(gap(31,'@project','Snapshot changed during scan'))
    counts={}
    for row in issues:
        identity=(row['path'],row['rule_id'],row['locator'])
        counts[identity]=counts.get(identity,0)+1
        if counts[identity]>1:
            row['locator']+=':'+str(counts[identity])
            row['finding_id']=digest([row['finding_id'],row['locator']])[:20]
    return snap,key,issues,stats
