"""Read a saved audit view without modifying its ledger."""
import argparse
import sys
sys.dont_write_bytecode=True
from pathlib import Path
from common import require,strict_json,digest,canonical,ordinary

PROFILES={
    'MEASURE_CODE.md':'f9156b1aabd66cc24cac3f5823cdc643f5dcacc29f4ef759d43f7e04320f195e',
    'MEASURE_DOCS_AND_GATES.md':'f90e41162b474da87aad564771c3857945ad5efe782defd0d1bdf3effb0217dc',
    'MEASURE_REPO.md':'6afca39f9ab16f50ef5547950134f7938409a624737ef6a5426674aea19f3238'
}


def profiles(folder):
    ordinary(folder)
    for name,key in PROFILES.items():
        path=folder/name
        ordinary(path)
        require(path.is_file(),'Missing '+name)
        require(digest(path.read_bytes())==key,'Changed '+name)
    return dict(verified_profiles=PROFILES.copy())


def table(rows):
    names=list(dict.fromkeys(k for item in rows for k in item))
    missing={}
    matrix=[]
    for i,row in enumerate(rows):
        matrix.append([row.get(k) for k in names])
        for k in names:
            if k not in row:
                missing.setdefault(k,[]).append(i)
    return dict(columns=names,absent=missing,rows=matrix)


def expand(data):
    fields=data['columns']
    require(len(set(fields))==len(fields))
    records=[]
    for values in data['rows']:
        require(len(values)==len(fields))
        records.append(dict(zip(fields,values)))
    for k,positions in data['absent'].items():
        require(k in fields)
        for n in positions:
            require(type(n)==int and n in range(len(records)) and k in records[n] and records[n][k] is None)
            records[n].pop(k)
    return records


def transform(data,convert,view):
    result=dict(data,view=view,stats=data['stats'].copy())
    for k in ('findings','resolved_findings'):
        result[k]=convert(data[k])
    for k in ('assertions','function_measurements'):
        if k in result['stats']:
            result['stats'][k]=convert(result['stats'][k])
    return result


def pack(data):
    if data.get('view')!='compact-v1':
        return data
    keys=[v['finding_id'] for v in data['findings']]
    by_id=dict(zip(keys,range(len(keys))))
    if len(keys)!=len(by_id) or set(data['evidence_request_ids'])-by_id.keys():
        return data
    out=transform(data,table,'packed-v1')
    out['request_rows']=list(map(by_id.__getitem__,out.pop('evidence_request_ids')))
    return out


def unpack(data):
    if data.get('view')=='compact-v1':
        return data
    require(data.get('view')=='packed-v1','Expected packed-v1 or compact-v1')
    out=transform(data,expand,'compact-v1')
    ids=[]
    for i in out.pop('request_rows'):
        require(type(i)==int and i in range(len(out['findings'])))
        ids.append(out['findings'][i]['finding_id'])
    out['evidence_request_ids']=ids
    return out


def select_findings(data,field,key,output):
    ids=set()
    used=set()
    for col in ('findings','resolved_findings'):
        output[col]=[item for item in data[col] if item[field]==key]
        for row in output[col]:
            ids.add(row['finding_id'])
            used.update(row.get('manifest_refs',[]))
    require(ids,'No matching items')
    output['manifests']={str(i):data['manifests'][i] for i in sorted(used)}
    output['evidence_request_ids']=[k for k in data['evidence_request_ids'] if k in ids]


def select(data,field,key):
    excluded={'stats','manifests','evidence_request_ids','findings','resolved_findings'}
    output={k:v for k,v in data.items() if k not in excluded}
    output.update(view='partial-v1',selection={field:key})
    if field=='stat':
        require(key in data['stats'])
        output['stats']={key:data['stats'][key]}
        return output
    select_findings(data,field,key,output)
    return output


def arguments():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    choices=p.add_mutually_exclusive_group(required=True)
    for flag in ('pack','unpack','profiles'):
        choices.add_argument('--'+flag,action='store_true')
    for flag in ('rule','stat','finding'):
        choices.add_argument('--'+flag)
    return p.parse_args()


def main():
    a=arguments()
    if a.profiles:
        return profiles(a.source)
    data=unpack(strict_json(a.source.read_bytes()))
    if a.pack:
        return pack(data)
    if a.unpack:
        return data
    if a.rule:
        return select(data,'rule_id',a.rule)
    if a.stat:
        return select(data,'stat',a.stat)
    return select(data,'finding_id',a.finding)


if __name__=='__main__':
    try:
        sys.stdout.buffer.write(canonical(main())+b'\n')
    except (KeyError,ValueError,IndexError,OSError,TypeError,AttributeError) as error:
        sys.stdout.buffer.write(canonical(dict(error=str(error)))+b'\n')
        sys.exit(3)
