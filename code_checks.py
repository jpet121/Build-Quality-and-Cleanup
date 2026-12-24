"""Collect code facts and identify which judgments still need an actual reviewer."""
from pathlib import Path
from common import digest,review,gap,issue
from contracts import content_group


def obligation(path,kind,line,meaning):
    fingerprint=digest([path,kind,meaning])
    return dict(path=path,kind=kind,line=line,fingerprint=fingerprint,id=f'{kind}:{path}:{line}:{fingerprint[:16]}')


def limits(name,fn,issues,stats):
    where=f"{fn['symbol']}:{fn['start_line']}"
    stats['function_measurements'].append(dict(fn,path=name))
    for rule,field,limit in [(5,'lines',40),(6,'nesting',3),(7,'complexity',8)]:
        value=fn[field]
        key='max_'+('function_lines' if field=='lines' else field)
        stats[key]=max(stats.get(key,0),value)
        if value>limit:
            issues.append(issue(rule,name,value,limit,'Excess '+field,locator=where))
    for slot in fn['unused']:
        issues.append(issue(2,name,slot,'consumed input','Unused parameter or required signature conflict',locator=where))
    if fn['lines']<25:
        issues.append(review(8,name,fn,'Verify helper responsibility and three distinct resolved uses',where))


def review_structure(name,source,facts,issues,stats):
    for fn in facts['functions']:
        limits(name,fn,issues,stats)
    modules=[dict(symbol=name,lines=len(source.splitlines()),start_line=1)]+facts['modules']
    for module in modules:
        if module['lines']<25:
            loc=f"module:{module['symbol']}:{module['start_line']}"
            issues.append(review(9,name,module,'Verify three distinct resolved importing modules',loc))
    manifest=dict(callables=facts['functions'],types=facts['classes'],modules=modules)
    for rule,task in [(1,'Trace definitions and unreachable statements'),(2,'Check input bindings and callbacks'),
                      (3,'Verify responsibilities and necessary boundaries'),(4,'Inspect forwarding and delegation')]:
        issues.append(review(rule,name,manifest,task))


def inspect_code(name,source,snapshot,issues,stats):
    ext=Path(name).suffix.lower()
    language,rule=('python',10) if ext=='.py' else ('rust',33)
    if snapshot['mode'] not in (language,'mixed'):
        issues.append(gap(26,name,'Source outside selected language mode'))
        return []
    try:
        if language=='python':
            from python_syntax import PythonFacts
            facts=PythonFacts(source,name).facts
        else:
            import rust_checks
            facts=rust_checks.inspect(source)
    except (SyntaxError,ValueError,ImportError,RuntimeError,TypeError) as e:
        issues.append(gap(31,name,'Incomplete language checks: '+str(e)))
        return []
    review_structure(name,source,facts,issues,stats)
    for line,meaning in facts['assertions']:
        stats['assertions'].append(obligation(name,'test',line,meaning))
    if content_group(name,snapshot['configuration'])=='tests' or facts['assertions']:
        issues.append(review(rule,name,facts['assertions'],'Preserve tests and prevent disabled checks'))
    return facts['docs']
