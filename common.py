"""Wire types shared by scanners, saved reports and the controller."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat


def require(ok, reason='Invalid audit input'):
    if not ok:
        raise ValueError(reason)


def unique_pairs(items):
    out={}
    for k,v in items:
        require(k not in out,'Duplicate JSON key '+k)
        out[k]=v
    return out


def canonical(obj):
    return json.dumps(obj,allow_nan=False,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()


def strict_json(data):
    obj=json.loads(data,object_pairs_hook=unique_pairs)
    canonical(obj)
    return obj


def digest(value):
    return sha256(value if isinstance(value,bytes) else canonical(value)).hexdigest()


def shape(record,fields):
    require(isinstance(record,dict) and set(record)==set(fields.split()),'Expected fields '+fields)


def text(s):
    require(isinstance(s,str) and s.strip() and '\0' not in s,'Expected nonempty text')
    return s


def strings(seq):
    require(isinstance(seq,list) and len(set(map(text,seq)))==len(seq),'Expected unique text entries')
    return seq


def ordinary(path):
    try:
        info=path.lstat()
    except FileNotFoundError:
        return
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&1024,
            f'Redirected path: {path}')
    require(stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode),f'Unsupported file type: {path}')


def direct(path):
    path=Path(path).absolute()
    for part in (*reversed(path.parents),path):
        ordinary(part)
    return path.resolve()


def content_sequence(raw):
    if b'\0' not in raw:
        try:
            return raw.decode().splitlines(),True
        except UnicodeError:
            pass
    return raw,False


def issue(rule,path,observed,target,message,status='fail',locator='file',**details):
    key=f'REQ-{rule:02}' if type(rule)==int else rule
    row=dict(rule_id=key,path=path,observed=observed,target=target,message=message,
             locator=locator,status=status,**details)
    row['finding_id']=digest([key,path,locator,message,observed])[:20]
    row['evidence_kind']='agent review required' if details.get('request_type')=='semantic' else 'measurement'
    return row


def gap(rule,path,reason):
    return issue(rule,path,reason,'verified inputs',reason,'unverified',request_type='capability',baseline_blocking=True)


def review(rule,path,observed,reason,locator='file'):
    return issue(rule,path,observed,'source-specific verification',reason,'unverified',locator,request_type='semantic')
