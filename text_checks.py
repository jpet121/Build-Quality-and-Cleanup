"""Measure prose blocks while retaining source positions for manual review."""
import re
import unicodedata
from common import gap,issue,review

CONNECTORS="'’‐‑-"
ABBREVIATION=re.compile(r'\b(?:e\.g|i\.e|Mr|Mrs|Ms|Dr|Prof|vs|etc)\.',re.I)
FENCE=re.compile(r'^\s*([`]{3,}|~{3,})(.*)$')
INLINE=re.compile(r'(`+)(.+?)\1')
URL=re.compile(r'https?://[^\s<>]+',re.I)
LINK=re.compile(r'!?\[([^\]]*)\]\(([^)]+)\)')


def lexical(ch):
    return unicodedata.category(ch)[0] in 'LMN'


def joins_word(s,i,c):
    if i+1>=len(s) or not lexical(s[i+1]):
        return False
    return c in CONNECTORS or (c=='.' and s[i-1].isdigit() and s[i+1].isdigit())


def word_tokens(s):
    tokens=[]
    start=None
    for i,c in enumerate(s+' '):
        if lexical(c):
            if start is None:
                start=i
            continue
        if start is None:
            continue
        if joins_word(s,i,c):
            continue
        tokens.append(s[start:i])
        start=None
    return tokens


def inline(match):
    body=match[2]
    if len(body.split())>4 and re.search('[a-zA-Z]',body):
        return body
    return ' literal '


def table_cells(n,value):
    for cell in INLINE.sub(inline,value).strip('|').split('|'):
        if word_tokens(cell):
            yield n,cell.strip()


def blocks(content):
    pending=[]
    first=0
    for n,line in content:
        value=line.strip()
        separate=re.match(r'^(?:#{1,6}\s|[-+*>]\s|\d+[.)]\s|\|)',value)
        if separate or not value:
            if pending:
                yield first,' '.join(pending)
                pending=[]
        if value.startswith('|'):
            yield from table_cells(n,value)
            continue
        if not value:
            continue
        if not pending:
            first=n
        pending.append(re.sub(r'^\d+[.)]\s+','',value))
        if value.startswith('#'):
            yield first,' '.join(pending)
            pending=[]
    if pending:
        yield first,' '.join(pending)


def closes_fence(m,fence):
    return m and m[1][0]==fence[0] and len(m[1])>=len(fence) and not m[2].strip()


def prose(lines,path,findings,start):
    fence=None
    hidden=False
    for n,line in enumerate(lines,start):
        m=FENCE.match(line)
        if fence:
            if closes_fence(m,fence):
                fence=None
                hidden=False
                yield n,''
                continue
            if not hidden:
                yield n,line
            continue
        if m:
            fence=m[1]
            hidden=m[2].strip().lower() in {'python','py','rust','rs','sh','bash','json','toml','yaml','powershell','javascript','sql','html','css','xml'}
            yield n,''
        else:
            yield n,line
    if fence:
        findings.append(gap(31,path,'Unclosed fenced block'))


def measure_block(path,n,raw,passages,stats,findings):
    value=INLINE.sub(inline,LINK.sub(r'\1',raw))
    value=URL.sub(lambda m:' url '+('.' if m[0].endswith('.') else ''),value)
    value=ABBREVIATION.sub(' abbreviation ',value)
    value=re.sub(r'(?<=\d)\.(?=\d)','0',value)
    for sentence in re.split('[.!?]+',value):
        count=len(word_tokens(sentence))
        if not count:
            continue
        locator=f'line:{n}:{len(passages)+1}'
        passages.append(dict(locator=locator,text=raw,words=count))
        stats['prose_units']+=1
        stats['max_sentence_words']=max(stats['max_sentence_words'],count)
        if count>20:
            findings.append(issue(21,path,count,20,'Sentence exceeds word limit',locator=locator))


def measure(path,sections,findings,stats):
    passages=[]
    for start,source in sections:
        lines=source.splitlines()
        if len(lines)>120:
            findings.append(issue(20,path,len(lines),120,'Document length',locator=f'line:{start}'))
        for n,raw in blocks(prose(lines,path,findings,start)):
            measure_block(path,n,raw,passages,stats,findings)
    if passages:
        for rule,task in enumerate(('Check imperative active voice','Identify filler','Check qualifications and factual limits',
                                    'Compare instructions with enforcement'),22):
            findings.append(review(rule,path,dict(passages=passages),task))
