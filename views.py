"""Read saved review responses without opening ledgers or repeating operations."""
import argparse
from itertools import chain
from hashlib import sha256
import json
from pathlib import Path
import sys


def check(condition):
    if not condition:
        raise ValueError("Invalid or incompatible review data")


def table(rows):
    columns = list(dict.fromkeys(chain.from_iterable(rows)))
    missing = {}
    for key in columns:
        indexes = [i for i, row in enumerate(rows) if key not in row]
        if indexes:
            missing[key] = indexes
    return dict(columns=columns, rows=[[row.get(key) for key in columns] for row in rows],
                absent=missing)


def expand(data):
    columns = data['columns']
    check(len(set(columns)) == len(columns))
    rows = [dict(zip(columns, values, strict=True)) for values in data['rows']]
    for key, indexes in data['absent'].items():
        check(key in columns)
        check(len(set(indexes)) == len(indexes))
        for i in indexes:
            check(type(i) is int and 0 <= i < len(rows) and rows[i][key] is None)
            del rows[i][key]
    return rows


def pack(data):
    if data.get('view') != 'compact-v1':
        return data
    positions = {row['finding_id']: i for i, row in enumerate(data['findings'])}
    requests = data['evidence_request_ids']
    if len(positions) != len(data['findings']) or not positions.keys() >= set(requests):
        return data
    stats = data['stats'].copy()
    for name in ('function_measurements', 'assertions'):
        if name in stats:
            stats[name] = table(stats[name])
    result = dict(data, stats=stats, findings=table(data['findings']),
                  resolved_findings=table(data['resolved_findings']))
    result['view'] = 'packed-v1'
    result['request_rows'] = [positions[key] for key in result.pop('evidence_request_ids')]
    return result


def unpack(data):
    if data.get('view') == 'compact-v1':
        return data
    check(data.get('view') == 'packed-v1')
    stats = data['stats'].copy()
    for name in ('function_measurements', 'assertions'):
        if name in stats:
            stats[name] = expand(stats[name])
    result = dict(data, stats=stats, findings=expand(data['findings']),
                  resolved_findings=expand(data['resolved_findings']))
    rows = result['findings']
    indexes = result.pop('request_rows')
    check(all(type(i) is int and 0 <= i < len(rows) for i in indexes))
    result.update(view='compact-v1', evidence_request_ids=[rows[i]['finding_id'] for i in indexes])
    return result


def select(data, field, key):
    response = data.copy()
    for name in ('stats', 'findings', 'resolved_findings', 'manifests', 'evidence_request_ids'):
        response.pop(name, None)
    response.update(view='partial-v1', selection={field: key})
    if field == 'stat':
        response['stats'] = {key: data['stats'][key]}
        return response
    ids, refs = set(), set()
    for name in ('findings', 'resolved_findings'):
        response[name] = []
        for row in data[name]:
            if row[field] != key:
                continue
            response[name].append(row)
            ids.add(row['finding_id'])
            refs.update(row.get('manifest_refs', []))
    check(ids)
    response['manifests'] = {}
    for i in sorted(refs):
        check(type(i) is int)
        check(0 <= i < len(data['manifests']))
        response['manifests'][str(i)] = data['manifests'][i]
    response['evidence_request_ids'] = list(filter(ids.__contains__, data['evidence_request_ids']))
    return response


# Original STEP 3 handoff.
PROFILES = {'MEASURE_CODE.md': 'f9156b1aabd66cc24cac3f5823cdc643f5dcacc29f4ef759d43f7e04320f195e',
 'MEASURE_DOCS_AND_GATES.md': 'f90e41162b474da87aad564771c3857945ad5efe782defd0d1bdf3effb0217dc',
 'MEASURE_REPO.md': '6afca39f9ab16f50ef5547950134f7938409a624737ef6a5426674aea19f3238'}


def profiles(folder):
    if folder.is_symlink():
        raise ValueError('Linked profile directory')
    for name, expected in PROFILES.items():
        path = folder / name
        if path.is_symlink() or not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Missing or changed profile ' + name)
    return {'verified_profiles': PROFILES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    modes = parser.add_mutually_exclusive_group(required=True)
    for name in ('rule', 'finding', 'stat'):
        modes.add_argument('--' + name)
    for name in ('unpack', 'profiles', 'pack'):
        modes.add_argument('--' + name, action='store_true')
    args = parser.parse_args()
    if args.profiles:
        return profiles(args.source)
    data = unpack(json.loads(args.source.read_text(encoding='utf-8-sig')))
    if args.unpack:
        return data
    if args.pack:
        return pack(data)
    for key, value in [('rule_id', args.rule), ('finding_id', args.finding), ('stat', args.stat)]:
        if value is not None:
            return select(data, key, value)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        print(json.dumps(main(), ensure_ascii=False, separators=(',', ':')))
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as error:
        sys.exit(f'Review unavailable: {error}')
