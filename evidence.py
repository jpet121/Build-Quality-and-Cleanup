"""Bind review and execution records to exact scope, configuration, phase and source."""
from datetime import datetime
from pathlib import Path
import re

from common import gap,issue,require,shape,strings,text

PER_CONFIG={f'REQ-{i:02}' for i in (1,2,3,4,8,9,10,33)}
CONTRACT={'REQ-10','REQ-11','REQ-33','REQ-34'}


def address(row):
    return row['rule_id'],row['path'],row['locator']


def review_keys(snap,identifier,findings,baseline):
    configs=[r['id'] for r in snap['configuration']['configurations']]
    result={}
    unchanged=not baseline or baseline['snapshot_id']==identifier
    for item in findings:
        if (item['status'],item.get('request_type','semantic'))==('unverified','semantic'):
            if item['rule_id']=='REQ-35' and unchanged:
                continue
            result[address(item)]=set(configs if item['rule_id'] in PER_CONFIG else configs[:1])
    return result


def evidence_index(events,identifier,phase,reuse):
    result={}
    for event in events:
        if event['kind']!='semantic_evidence':
            continue
        v=event['payload']
        if v['snapshot_id']!=identifier or not (v['phase']==phase or reuse and v['phase']=='baseline'):
            continue
        owner=v['artifact']
        for rule in v['rule_ids']:
            key=rule,owner['path'],owner['locator']
            result.setdefault(key,{})[v['configuration_id']]=v
    return result


def validate_citations(v,rows):
    for citation in v['evidence']:
        shape(citation,'path sha256 locator')
        row=rows[citation['path']]
        require(row['sha256']==citation['sha256'],'Stale citation')
        where=text(citation['locator'])
        if where!='file':
            match=re.fullmatch(r'line:(\d+)(?::unit:\d+)?',where)
            require(match and 1<=int(match[1])<=(row['text_lines'] or 0),'Use a current file or line locator')


def validate_semantic(v,snap,identifier,keys):
    src=v['artifact']
    shape(src,'path source_sha256 locator')
    require(v['status'] in ('pass','fail','conflict','unverified'))
    require(len(text(v['rationale']).split())>=3,'Explain the source-specific judgment')
    rows={row['path']:row for row in snap['files']+snap['external']}
    rows['@project']=dict(sha256=identifier,text_lines=None)
    require(rows[src['path']]['sha256']==src['source_sha256'],'Stale source digest')
    for code in strings(v['rule_ids']):
        key=code,src['path'],src['locator']
        require(v['configuration_id'] in keys.get(key,set()),'No matching review request')
    require(v['rule_ids'] and type(v['evidence'])==list and v['evidence'],'Reference actual evidence')
    validate_citations(v,rows)


def validate_command(command,test,root):
    shape(command,'argv cwd environment')
    cwd=Path(command['cwd'])
    require(cwd.is_absolute() and cwd.resolve()==(root/test['cwd']).resolve() and cwd.resolve().is_relative_to(root)
            and cwd.is_dir() and command['argv']==test['argv'],'Incorrect test invocation')


def validate_environment(env):
    require(isinstance(env,dict) and all(isinstance(s,str) for s in env.values()))
    text(env['execution_tool'])
    begin,end=(datetime.fromisoformat(env[k].replace('Z','+00:00')) for k in ('started_at','ended_at'))
    require(begin.tzinfo and end.tzinfo and end>=begin,'Invalid execution interval')


def validate_transcript(v):
    shape(v['transcript'],'stdout stderr')
    require(all(isinstance(s,str) for s in v['transcript'].values()),'Invalid transcript')
    require(any(s.strip() for s in v["transcript"].values()),"Supply actual execution output")


def validate_result(v,stats,config,test):
    result=v['result']
    shape(result,'status exit_code assertion_ids')
    require(type(result['exit_code']) is int and result['status']==('pass' if result['exit_code']==0 else 'fail'))
    actual=set(strings(result['assertion_ids']))
    proof={r['id'] for r in stats['assertions'] if r['kind']=='test'}
    require(actual<=proof|{f"test:{config['id']}:{test['id']}"},'Unknown assertion')
    validate_transcript(v)


def validate_test(v,snap,stats,config):
    test,=[item for item in config['tests'] if item['id']==v['test_id']]
    command=v['command']
    validate_command(command,test,Path(snap['root']))
    env=command['environment']
    validate_environment(env)
    if any(row['path'].lower().endswith('.rs') and row['role']=='maintained' for row in snap['files']):
        require(any(env.get(k,'').strip() for k in ('rustc_version','rust_runner')),'Rust execution requires runner evidence')
    validate_result(v,stats,config,test)


def validate_producer(v):
    shape(v['producer'],'kind session_id')
    require(v['producer']['kind']=='agent' and text(v['producer']['session_id']))


def validate_batch(values,snap,key,findings,stats,baseline):
    require(isinstance(values,list) and values,'Empty batch')
    scope=review_keys(snap,key,findings,baseline)
    fields={'semantic_evidence':'rule_ids artifact status rationale evidence',
            'test_evidence':'test_id command result transcript'}
    for v in values:
        require(v['kind'] in fields,'Only review and test records are accepted')
        shape(v,'version kind snapshot_id phase configuration_id producer '+fields[v['kind']])
        require(type(v['version']) is int and v['version']==1)
        require(v['snapshot_id']==key,'Stale snapshot. Verify again.')
        require(v['phase']==('candidate' if baseline else 'baseline'),'Wrong review phase')
        validate_producer(v)
        config,=[c for c in snap['configuration']['configurations'] if c['id']==v['configuration_id']]
        if v['kind']=='semantic_evidence':
            validate_semantic(v,snap,key,scope)
        else:
            validate_test(v,snap,stats,config)


def current_results(events,key,phase,reuse):
    current={}
    for e in events:
        if e['kind']=='test_evidence':
            v=e['payload']
            if v['snapshot_id']==key and (v['phase']==phase or reuse and v['phase']=='baseline'):
                current[v['configuration_id'],v['test_id']]=v['result']
    return current


def configuration_findings(cfg,current,expected,phase):
    name=cfg['id']
    missing=expected.copy()
    if not cfg['tests']:
        yield gap(30,'@project','Missing test plan for '+name)
    for test in cfg['tests']:
        testid=test['id']
        proof=current.get((name,testid))
        if proof and proof['status']=='pass' and proof['assertion_ids']:
            missing.difference_update(proof['assertion_ids'])
            continue
        yield issue(30,'@project',dict(configuration=name,test=testid),'verified passing transcript',
                    'Execute the declared test separately','fail' if proof else 'unverified',
                    f'test:{name}:{testid}',request_type='test',phase=phase,test_id=testid,
                    configuration_id=name,expected_assertion_ids=sorted(expected))
    if missing:
        yield issue(10,'@project',dict(configuration=name,missing=sorted(missing)),'all current assertions',
                    'Missing execution coverage','unverified',locator='coverage:'+name,request_type='capability')


def test_findings(snap,key,events,phase,stats,reuse):
    current=current_results(events,key,phase,reuse)
    expected={r['id'] for r in stats['assertions'] if r['kind']=='test'}
    for cfg in snap['configuration']['configurations']:
        yield from configuration_findings(cfg,current,expected,phase)


def review_result(row,proofs,required,phase,reuse):
    left=sorted(c for c in required if proofs.get(c,{}).get('status')!='pass')
    if not left:
        reused=reuse and any(v['phase']=='baseline' for v in proofs.values())
        return dict(row,status='pass',evidence_kind='agent-supplied',
                    configuration_ids=sorted(required),reused_baseline=reused)
    priority={'conflict':0,'unverified':1,'fail':2}
    state=min((proofs.get(c,{}).get('status','unverified') for c in left),key=priority.__getitem__)
    return dict(row,phase=phase,request_type='semantic',configuration_ids=left,status=state)


def evaluate(snap,key,findings,stats,events,baseline):
    phase='candidate' if baseline else 'baseline'
    reuse=(baseline or {}).get('snapshot_id')==key
    keys=review_keys(snap,key,findings,baseline)
    index=evidence_index(events,key,phase,reuse)
    pending=list(test_findings(snap,key,events,phase,stats,reuse))
    freeze=not pending
    done=[]
    for row in findings:
        k=address(row)
        if k not in keys:
            if (row['rule_id'],row.get('request_type'))!=('REQ-35','semantic'):
                pending.append(row)
                freeze=freeze and not row.get('baseline_blocking')
            continue
        result=review_result(row,index.get(k,{}),keys[k],phase,reuse)
        if result['status']=='pass':
            done.append(result)
        else:
            pending.append(result)
            freeze=freeze and row['rule_id'] not in CONTRACT
    return pending,done,freeze
