"""Measure independent lexical scopes, including closures and comprehension bindings."""
import ast
from types import CodeType
import dis

CALLABLE=(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda)
CONTROL=(ast.If,ast.IfExp,ast.For,ast.AsyncFor,ast.While,ast.Try,ast.With,ast.AsyncWith,ast.Match,ast.ExceptHandler)
BRANCH=(ast.If,ast.IfExp,ast.For,ast.AsyncFor,ast.While,ast.ExceptHandler)


def branch_count(node):
    if isinstance(node,ast.BoolOp):
        return len(node.values)-1
    if isinstance(node,ast.Match):
        return max(len(node.cases)-1,0)+sum(c.guard is not None for c in node.cases)
    if isinstance(node,ast.comprehension):
        return 1+len(node.ifs)
    return int(isinstance(node,BRANCH))


def metrics(node,source):
    complexity=1
    nesting=0
    boundaries=[]
    stack=[(n,0) for n in ast.iter_child_nodes(node)]
    while stack:
        cur,depth=stack.pop()
        if isinstance(cur,(*CALLABLE,ast.ClassDef)):
            boundaries.append(dict(node_type=type(cur).__name__,start_line=cur.lineno,end_line=cur.end_lineno))
            continue
        complexity+=branch_count(cur)
        depth+=len(getattr(cur,'generators',()))
        depth+=int(isinstance(cur,CONTROL))
        nesting=max(nesting,depth)
        for child in ast.iter_child_nodes(cur):
            sibling=(isinstance(cur,ast.If) and isinstance(child,ast.If) and child in cur.orelse
                     and source[child.lineno-1].lstrip().startswith('elif '))
            stack.append((child,depth-int(sibling)))
    return complexity,nesting,sorted(boundaries,key=lambda b:b['start_line'])


def input_reads(code):
    """Identify actual argument reads. Skip the temporary binding of an inlined comprehension."""
    reads=set()
    shadow=set()
    for op in dis.get_instructions(code):
        key=op.argval
        if op.opname=='LOAD_FAST_AND_CLEAR':
            shadow.add(key)
            continue
        if op.opname.startswith('LOAD_FAST') or op.opname in ('LOAD_DEREF','LOAD_CLASSDEREF'):
            names=key if type(key)==tuple else (key,)
            reads.update(set(names)-shadow)
    for child in code.co_consts:
        if isinstance(child,CodeType):
            reads.update(input_reads(child).intersection(child.co_freevars))
    return reads


def compiled_scopes(source,path):
    result={}
    stack=[compile(source,path,'exec',dont_inherit=True)]
    while stack:
        code=stack.pop()
        result[code.co_name,code.co_firstlineno]=code
        stack.extend(k for k in code.co_consts if isinstance(k,CodeType))
    return result


def comment_end(node,lines):
    end=node.end_lineno
    pos=end
    while pos<len(lines):
        line=lines[pos]
        if line.strip() and not (line.lstrip().startswith('#') and len(line)-len(line.lstrip())>node.col_offset):
            break
        pos+=1
        if line.strip():
            end=pos
    return end


def function(node,lines,codes):
    symbol=getattr(node,'name','<lambda>')
    start=min([node.lineno]+[item.lineno for item in getattr(node,'decorator_list',[])])
    end=comment_end(node,lines)
    code=codes.get((symbol,start))
    args=node.args
    params=[a.arg for a in [*args.posonlyargs,*args.args,*args.kwonlyargs,args.vararg,args.kwarg] if a]
    complexity,nesting,bounds=metrics(node,lines)
    reads=input_reads(code) if code and params else set(params)
    unused=[p for p in params if p not in reads]
    return dict(symbol=symbol,start_line=start,end_line=end,lines=end-start+1,complexity=complexity,nesting=nesting,
                metric_scope_boundaries=bounds,binding_scope_boundaries=bounds,parameters=params,unused=unused)


def is_assertion(n):
    if isinstance(n,ast.Assert):
        return True
    return isinstance(n,ast.Call) and getattr(n.func,'attr','').startswith(('assert','fail','raises','warns'))


class PythonFacts:
    def __init__(self,source,path):
        tree=ast.parse(source,filename=path)
        lines=source.splitlines()
        codes=compiled_scopes(source,path)
        self.facts=dict(functions=[],modules=[],assertions=[],classes=[],docs=[])
        for n in ast.walk(tree):
            if isinstance(n,CALLABLE):
                self.facts['functions'].append(function(n,lines,codes))
            if isinstance(n,ast.ClassDef):
                self.facts['classes'].append(dict(symbol=n.name,start_line=n.lineno))
            if isinstance(n,(ast.ClassDef,ast.Module,ast.FunctionDef,ast.AsyncFunctionDef)):
                doc=ast.get_docstring(n,clean=False)
                if doc:
                    self.facts['docs'].append((n.body[0].lineno,doc))
            if is_assertion(n):
                self.facts['assertions'].append((n.lineno,ast.dump(n,include_attributes=False)))
