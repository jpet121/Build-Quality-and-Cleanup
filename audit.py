"""Audit a project without running it. Record actual external checks and verify their currency."""
import sys
sys.dont_write_bytecode=True
import argparse
from collections import Counter
from pathlib import Path
import uuid
from common import canonical,strict_json,require,direct,gap
from engine import assess
from contracts import compare_snapshots,measure_groups,preserve_contracts,preserved_sources
from evidence import validate_batch,evaluate
from storage import append_event,read_run,guard,original_contract,original_baseline,render_summary,recover,outside
import views


def summary_view(result):
    out={k:v for k,v in result.items() if k not in ('findings','resolved_findings','evidence_requests')}
    stats={k:v for k,v in out['stats'].items() if not isinstance(v,list)}
    return dict(out,stats=stats,request_count=len(result['evidence_requests']),finding_count=len(result['findings']))


def response_view(result,summary):
    if summary:
        return summary_view(result)
    keys=[row['finding_id'] for row in result['findings']]
    if len(set(keys))!=len(keys):
        return result
    pool={}
    manifests=[]
    output=dict(result,view='compact-v1',manifests=manifests)
    output['evidence_request_ids']=[item['finding_id'] for item in output.pop('evidence_requests')]
    for section in ('findings','resolved_findings'):
        output[section]=[compress(row,pool,manifests) for row in result[section]]
    return output


def is_manifest(values):
    return isinstance(values,list) and values and all(isinstance(x,dict) for x in values)


def manifest_values(obj):
    field=None
    values=obj
    if isinstance(obj,dict):
        for field,values in obj.items():
            if isinstance(values,list) and values and isinstance(values[0],dict):
                break
        else:
            return None,None
        if not field:
            return None,None
    if not is_manifest(values):
        return None,None
    return field,values


def compress(row,pool,manifests):
    obj=row['observed']
    field,values=manifest_values(obj)
    if values is None:
        return row
    indexes=[]
    for item in values:
        key=canonical(item)
        if key not in pool:
            pool[key]=len(manifests)
            manifests.append(item)
        indexes.append(pool[key])
    out=dict(row,manifest_refs=indexes,manifest_field=field)
    if field:
        out['observed']={k:v for k,v in obj.items() if k!=field}
    else:
        del out['observed']
    return out


def outcome(rows):
    states={v['status'] for v in rows}
    if states & {'unverified','conflict'}:
        return 'unverified'
    return 'fail' if 'fail' in states else 'pass'


def rule_inventory(pending,done):
    counts=Counter(row['rule_id'] for row in done)
    rules={f'REQ-{n:02}':[] for n in range(1,36)}
    for row in pending:
        if row['rule_id'] in rules:
            rules[row['rule_id']].append(row)
    return {rule:dict(status=outcome(rows),pending=len(rows),resolved=counts[rule])
            for rule,rows in rules.items()}


def cleanup_result(stats,status,verified,baseline):
    cleanup=stats['cleanup']['status']
    clean=verified and status=='pass' and cleanup=='eligible' and baseline is not None
    if cleanup=='eligible':
        cleanup='reduced' if clean else 'review_pending'
    return cleanup,clean


def report(path,key,stats,pending,done,baseline,verified):
    compliance=outcome(r for r in pending if r['rule_id']!='REQ-35')
    status=outcome(pending)
    cleanup,clean=cleanup_result(stats,status,verified,baseline)
    return dict(snapshot_id=key,ledger=str(path),stats=stats,findings=pending,resolved_findings=done,
                evidence_requests=[v for v in pending if v['status']=='unverified'],resolved_evidence=len(done),
                rule_inventory=rule_inventory(pending,done),compliance_status=compliance,status=status,cleanup_status=cleanup,
                cleanup_succeeded=clean,baseline_frozen=bool(baseline),
                baseline_snapshot_id=baseline['snapshot_id'] if baseline else None)


def begin(a):
    root=direct(a.project)
    plan=strict_json(a.scope.read_bytes())
    config=dict(project=str(root),mode=a.mode,plan=plan)
    data=assess(root,a.mode,plan)
    dest=direct(a.runs_dir)/('run-'+uuid.uuid4().hex)
    outside(dest,config)
    dest.mkdir(parents=True)
    ledger=dest/'run.jsonl'
    with guard(ledger):
        events=[]
        append_event(ledger,events,'plan',config)
        snap,key,findings,stats=data
        append_event(ledger,events,'snapshot',dict(id=key,value=snap))
        append_event(ledger,events,'assessment',dict(snapshot_id=key,findings=findings,stats=stats))
        return summarize(ledger,events,data,None,False)


def summarize(path,events,data,base,verify):
    snap,key,findings,stats=data
    pending,done,_=evaluate(snap,key,findings,stats,events,base)
    stats['size_profile']=measure_groups(snap)
    original=base or original_contract(events)
    pending.extend(preserved_sources(snap,original['snapshot']))
    if not base:
        pending.append(gap(30,'@project','Freeze original passing tests and contract reviews before repair'))
        stats['cleanup']=dict(status='awaiting_baseline',changed=False)
    else:
        comparison=compare_snapshots(base['snapshot'],snap)
        comparison.update(changed=key!=base['snapshot_id'],baseline_snapshot_id=base['snapshot_id'])
        stats['cleanup']=comparison
    if original['snapshot_id']!=key:
        preserve_contracts(stats,original,pending)
    result=report(path,key,stats,pending,done,base,verify)
    if verify:
        append_event(path,events,'snapshot',dict(id=key,value=snap))
        append_event(path,events,'assessment',dict(snapshot_id=key,findings=pending,stats=stats))
    render_summary(path,result)
    if verify and result['status']=='pass':
        append_event(path,events,'completion',dict(snapshot_id=key,status='pass',cleanup_succeeded=result['cleanup_succeeded']))
    return result


def record(path,events,data,base):
    snap,key,findings,stats=data
    require(base or original_contract(events)['snapshot_id']==key,'Stale original snapshot')
    values=strict_json(sys.stdin.buffer.read())
    batch=values if isinstance(values,list) else [values]
    validate_batch(batch,snap,key,findings,stats,base)
    for value in batch:
        append_event(path,events,value['kind'],value)
    if not base and evaluate(snap,key,findings,stats,events,None)[2]:
        append_event(path,events,'baseline',dict(snapshot_id=key,assertions=stats['assertions'],
                                                debug_records=stats['debug_records']))
        base=original_baseline(events)
    result=summarize(path,events,data,base,False)
    result['accepted']=dict(kind=batch[-1]['kind'],count=len(batch),evidence_kind='agent-supplied')
    return result


def execute(a):
    views.profiles(Path(__file__).resolve().with_name('profiles'))
    if a.command=='audit':
        return begin(a)
    child=getattr(a,'recover_to',None)
    path=recover(a.run,child) if child else read_run(a.run)[0]
    with guard(path):
        path,events,_,plan=read_run(path)
        baseline=original_baseline(events)
        data=assess(Path(plan['project']),plan['mode'],plan['plan'])
        if a.command=='record':
            return record(path,events,data,baseline)
        result=summarize(path,events,data,baseline,True)
        if child:
            result['recovered_from']=str(a.run.resolve())
        return result


class Parser(argparse.ArgumentParser):
    def error(self,message):
        raise ValueError(message)


def arguments():
    parser=Parser(description=__doc__)
    subs=parser.add_subparsers(dest='command',required=True)
    for action in ('audit','verify','record'):
        p=subs.add_parser(action)
        formats=p.add_mutually_exclusive_group()
        for opt in ('summary','compact','packed'):
            formats.add_argument('--'+opt,action='store_true')
        if action=='audit':
            for flag in ('project','scope','runs-dir'):
                p.add_argument('--'+flag,required=True,type=Path)
            p.add_argument('--mode',required=True,choices=('python','rust','mixed'))
        else:
            p.add_argument('--run',required=True,type=Path)
        if action=='verify':
            p.add_argument('--recover-to',type=Path)
    return parser.parse_args()


def main():
    try:
        args=arguments()
        result=execute(args)
        code={'pass':0,'fail':1,'unverified':2}[result['status']]
        if args.summary or args.compact or args.packed:
            result=response_view(result,args.summary)
        if args.packed:
            result=views.pack(result)
        raw=canonical(result)
    except (OSError,KeyError,IndexError,AttributeError,ValueError,TypeError,StopIteration,OverflowError,RecursionError) as exc:
        raw=canonical(dict(error=str(exc) or 'Incomplete ledger'))
        code=3
    sys.stdout.buffer.write(raw+b'\n')
    return code


if __name__=='__main__':
    sys.exit(main())
