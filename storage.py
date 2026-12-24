"""Append-only v1 audit ledgers with checked parent links and isolated recovery."""
from contextlib import contextmanager
from pathlib import Path
import os
import uuid
from common import canonical,digest,direct,ordinary,require,shape,strict_json


def writable_output(path):
    direct(path)
    require(not path.exists() or path.is_file() and path.stat().st_nlink==1,'Unsafe output alias')


def outside(path,plan):
    target=direct(path)
    for raw in [plan['project']]+[e['path'] for e in plan['plan']['readable_external']]:
        require(not target.is_relative_to(Path(raw).resolve()),'Output overlaps assessed sources')


@contextmanager
def guard(path):
    lock=path.with_suffix('.guard')
    writable_output(lock)
    with lock.open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            if not f.tell():
                f.write(b'0')
                f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def append_event(ledger,events,kind,payload):
    writable_output(ledger)
    last=events[-1] if events else {}
    row=dict(kind=kind,payload=payload,sequence=len(events),version=1,
             previous_hash=last.get('event_hash','0'*64),run_id=last.get('run_id',ledger.parent.name))
    row['event_hash']=digest(row)
    with ledger.open('ab') as stream:
        stream.write(canonical(row)+b'\n')
        stream.flush()
        os.fsync(stream.fileno())
    events.append(row)
    return row


def load_events(ledger,partial=False):
    raw=ledger.read_bytes()
    end=raw.rfind(b'\n')+1
    require(partial or end==len(raw),'Interrupted ledger tail. Use --recover-to with a new directory.')
    previous='0'*64
    rows=[]
    for line in raw[:end].splitlines():
        event=strict_json(line)
        shape(event,'version run_id kind payload sequence previous_hash event_hash')
        checksum=event.pop('event_hash')
        require(event['version']==1 and type(event['version']) is int and digest(event)==checksum,'Invalid ledger checksum')
        require(event['sequence']==len(rows) and event['previous_hash']==previous,'Broken ledger sequence')
        require(not rows or event['run_id']==rows[0]['run_id'],'Mixed ledger identities')
        event['event_hash']=previous=checksum
        rows.append(event)
    return rows,end


def read_run(path,partial=False):
    path=direct(path)
    require(path.name=='run.jsonl','Use the original run.jsonl')
    for p in (path,path.with_name('SUMMARY.md'),path.with_suffix('.guard')):
        writable_output(p)
    rows,end=load_events(path,partial)
    require(rows and rows[0]['kind']=='plan','Missing plan')
    plan=rows[0]['payload']
    shape(plan,'project mode plan')
    require(plan['mode'] in ('python','rust','mixed'))
    outside(path,plan)
    return path,rows,end,plan


def original_contract(events):
    initial=next(row['payload'] for row in events if row['kind']=='snapshot')
    assessed=next(row['payload'] for row in events if row['kind']=='assessment')
    require(digest(initial['value'])==initial['id']==assessed['snapshot_id'],'Broken original snapshot')
    stats=assessed['stats']
    return dict(snapshot_id=initial['id'],snapshot=initial['value'],assertions=stats['assertions'],
                debug_records=stats.get('debug_records',[]))


def original_baseline(events,seen=()):
    for event in events:
        if event['kind']=='baseline':
            info=original_contract(events)
            require(event['payload']['snapshot_id']==info['snapshot_id'],'Wrong frozen snapshot')
            return dict(info,event_hash=event['event_hash'],origin_events=events[:event['sequence']+1])
        if event['kind']=='recovery':
            link=event['payload']
            path=direct(link['parent'])
            require(path not in seen,'Recovery cycle')
            raw=path.read_bytes()
            require(digest(raw)==link['full_sha256'],'Parent changed after recovery')
            _,rows,n,plan=read_run(path,True)
            require(n==link['prefix_length'] and digest(raw[:n])==link['prefix_sha256'],'Invalid recovery prefix')
            require(plan==events[0]['payload'] and raw==path.read_bytes(),'Recovery source changed')
            original=original_baseline(rows,(*seen,path))
            require(original and original['event_hash']==link['baseline_event_hash'],'Invalid recovery baseline')
            return original
    return None


def recover(path,target):
    source,events,end,plan=read_run(path,True)
    raw=source.read_bytes()
    original=original_baseline(events)
    require(original,'Cannot recover without a complete baseline')
    outside(target,plan)
    require(not target.exists(),'Use a new recovery directory')
    require(source.read_bytes()==raw and load_events(source,True)==(events,end),'Parent changed during recovery')
    target.mkdir(parents=True)
    child=target/'run.jsonl'
    rows=[]
    with guard(child):
        append_event(child,rows,'plan',plan)
        append_event(child,rows,'recovery',dict(parent=str(source),full_sha256=digest(raw),prefix_length=end,
                     prefix_sha256=digest(raw[:end]),baseline_event_hash=original['event_hash']))
    return child


def render_summary(ledger,result):
    path=ledger.with_name('SUMMARY.md')
    writable_output(path)
    stats=result['stats']
    previous=stats['cleanup'].get('baseline',{}).get('groups',{})
    lines=['# Audit snapshot','',result['snapshot_id'],'',
           f"Compliance **{result['compliance_status']}** · Cleanup **{result['cleanup_status']}**",
           '', '| Category | Original bytes | Current bytes | Lines | Files |','|---|---:|---:|---:|---:|']
    for group,row in stats['size_profile']['groups'].items():
        old=previous.get(group,{}).get('bytes','—')
        lines.append(f"| {group} | {old} | {row['bytes']} | {row['lines']} | {row['files']} |")
    lines.extend(['',f"Pending findings {len(result['findings'])}. Review [the ledger](run.jsonl) before acting."])
    tmp=ledger.with_name(uuid.uuid4().hex+'.tmp')
    with tmp.open('x',encoding='utf8') as f:
        f.write('\n'.join(lines)+'\n')
    tmp.replace(path)
