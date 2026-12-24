"""Collect measurements from the native Rust grammar without invoking a build."""
from common import require


def nodes(root):
    stack=[root]
    while stack:
        n=stack.pop()
        yield n
        stack.extend(reversed(n.named_children))


def value(node):
    return node.text.decode()


def span(n):
    start=n.start_point.row+1
    prev=n.prev_named_sibling
    while prev and prev.type=='attribute_item':
        start=prev.start_point.row+1
        prev=prev.prev_named_sibling
    end=n.end_point.row+1
    name=n.child_by_field_name('name')
    return dict(symbol=value(name) if name else '<closure>',start_line=start,end_line=end,lines=end-start+1)


CALLS={'function_item','closure_expression','async_block'}
CONTROLS={'if_expression','for_expression','while_expression','loop_expression','match_expression'}


def branch_count(node):
    k=node.type
    if k in {'if_expression','for_expression','while_expression','try_expression'}:
        return 1
    if k=='match_block':
        return max(sum(n.type=='match_arm' for n in node.named_children)-1,0)
    if k=='binary_expression':
        return int(any(c.type in ('&&','||') for c in node.children))
    if k in ('match_pattern','let_declaration'):
        return int(any(c.type in ('if','else') for c in node.children))
    return 0


def metrics(body):
    stack=[(body,0)]
    complexity=1
    nesting=0
    bounds=[]
    while stack:
        node,depth=stack.pop()
        k=node.type
        if k in CALLS and node!=body:
            bounds.append(dict(node_type=k,**span(node)))
            continue
        if k in CONTROLS:
            depth+=1
            nesting=max(depth,nesting)
        complexity+=branch_count(node)
        stack.extend((child,depth) for child in node.named_children)
    return dict(nesting=nesting,complexity=complexity,metric_scope_boundaries=bounds,binding_scope_boundaries=bounds)


def parameters(params,reads):
    args,unused=[],[]
    for slot in params.named_children if params else ():
        pattern=slot.child_by_field_name('pattern') or slot
        if slot.type in ('line_comment','block_comment','attribute_item'):
            continue
        names={value(n) for n in nodes(pattern) if n.type in ('identifier','self','shorthand_field_identifier')}
        args.append(value(pattern))
        if not names.intersection(reads):
            unused.append(value(pattern))
    return args,unused


def callable_info(node):
    params=node.child_by_field_name('parameters')
    body=node.child_by_field_name('body') or node
    reads={value(n) for n in nodes(body) if n.type in ('identifier','self')}
    args,unused=parameters(params,reads)
    return dict(span(node),parameters=args,unused=unused,**metrics(body))


def record_text(node,data):
    if node.type=='macro_invocation' and value(node).startswith(('assert','debug_assert','panic!')):
        data['assertions'].append((node.start_point.row+1,value(node)))
    if node.type in ('line_comment','block_comment') and value(node).startswith(('///','//!','/**','/*!')):
        data['docs'].append((node.start_point.row+1,value(node)[3:]))


def inspect(source):
    from tree_sitter import Parser,Language
    import tree_sitter_rust
    tree=Parser(Language(tree_sitter_rust.language())).parse(source.encode())
    require(not tree.root_node.has_error,'Rust parse incomplete')
    data=dict(functions=[],classes=[],modules=[],assertions=[],docs=[])
    for node in nodes(tree.root_node):
        if node.type in CALLS:
            data['functions'].append(callable_info(node))
        if node.type=='mod_item' and node.child_by_field_name('body'):
            data['modules'].append(span(node))
        if node.type in ('struct_item','impl_item','trait_item'):
            data['classes'].append(span(node))
        record_text(node,data)
    return data
