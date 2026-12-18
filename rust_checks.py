import importlib.metadata
from collections import Counter
from itertools import filterfalse
from operator import methodcaller
from pathlib import PurePosixPath
import re

from common import assertion_record, require

RUST_FUNCTIONS = {'function_item', 'closure_expression'}
RUST_CONTROL = {'if_expression', 'while_expression', 'for_expression', 'loop_expression',
                'match_expression', 'try_block', 'unsafe_block'}


def rust_start(node):
    start = node.start_point.row + 1
    previous = node.prev_named_sibling
    while previous is not None and previous.type == "attribute_item":
        start = previous.start_point.row + 1
        previous = previous.prev_named_sibling
    return start


def rust_function(node, path, symbol):
    body = node.child_by_field_name("body")
    require(body is not None, "Rust callable body unavailable")
    arguments, unused = rust_parameters(node, body)
    start, end = rust_start(node), node.end_point.row + 1
    branches, maximum = 1, 0
    stack = [(child, 0) for child in node.named_children]
    while stack:
        node, depth = stack.pop()
        if node.type in RUST_FUNCTIONS:
            continue
        level = depth + int(
            node.type in RUST_CONTROL and node.type not in {"unsafe_block", "try_block"}
        )
        maximum = max(maximum, level)
        branches += rust_decision(node)
        for child in node.named_children:
            sibling = node.type == "else_clause" and child.type == "if_expression"
            base = max(0, depth - 1) if sibling else level
            stack.append((child, base))
    return {
        "path": path,
        "symbol": symbol,
        "line": start,
        "end": end,
        "length": end - start + 1,
        "complexity": branches,
        "nesting": maximum,
        "arguments": arguments,
        "unused": unused,
    }


def rust_decision(node):
    simple = {
        "if_expression": 1,
        "while_expression": 1,
        "for_expression": 1,
        "try_expression": 1,
    }
    kind = node.type
    if kind in simple:
        return simple[kind]
    if kind == "let_declaration":
        alternative = node.child_by_field_name("alternative")
        return int(alternative is not None)
    tokens = Counter(child.type for child in node.children)
    if kind in {"binary_expression", "let_chain"}:
        booleans = tokens["&&"] + tokens["||"]
        patterns = max(0, tokens["let_condition"] - 1)
        return booleans + patterns
    if kind == "match_expression":
        body = node.child_by_field_name("body")
        arms = sum(child.type == "match_arm" for child in body.named_children)
        return max(0, arms - 1)
    if kind == "match_pattern":
        return tokens["if"]
    return 0


def rust_parameters(node, body):
    parameters = node.child_by_field_name("parameters")
    require(parameters is not None, "Rust parameter grammar unavailable")
    loaded, pending = set(), [(body, set())]
    while pending:
        item, shadowed = pending.pop()
        if item.type in RUST_FUNCTIONS:
            parameters = item.child_by_field_name("parameters")
            require(parameters is not None, "Nested Rust parameter grammar unavailable")
            names = re.findall(r"\b[A-Za-z_][A-Za-z_0-9]*\b", parameters.text.decode())
            shadowed = shadowed | set(names)
        if item.type in {"identifier", "self"}:
            loaded.update({item.text.decode()}.difference(shadowed))
        pending.extend((child, shadowed) for child in item.named_children)
    loaded = set(map(methodcaller("removeprefix", "r#"), loaded))
    parameters = node.child_by_field_name("parameters")
    arguments, unused = [], []
    for parameter in parameters.named_children:
        pattern = parameter.child_by_field_name("pattern") or parameter
        names = re.findall(r"\b(?:r#)?[A-Za-z_][A-Za-z_0-9]*\b", pattern.text.decode("utf-8"))
        meaningful = set(map(methodcaller("removeprefix", "r#"), names)).difference(
            {"_", "mut", "ref"}
        )
        signature = ",".join(names)
        arguments.append(signature)
        if not meaningful & loaded:
            unused.append(signature)
    return arguments, unused


def rust_facts(raw, path):
    from tree_sitter import Language, Parser
    import tree_sitter_rust
    require(importlib.metadata.version('tree-sitter') == '0.27.0', 'Use pinned tree-sitter 0.27.0')
    require(importlib.metadata.version('tree-sitter-rust') == '0.24.2', 'Use pinned Rust grammar 0.24.2')
    tree = Parser(Language(tree_sitter_rust.language())).parse(raw.encode('utf-8'))
    require(not tree.root_node.has_error, 'Rust parser reported error/missing syntax')
    components = list(PurePosixPath(path).with_suffix('').parts)
    components = list(filterfalse({'src', 'lib', 'main', 'mod'}.__contains__, components))
    module = '::'.join(['crate'] + components)
    facts = {'path': path, 'functions': [], 'classes': [], 'assertions': [], 'imports': {}, 'calls': [],
             'modules': [{'symbol': module, 'line': 1, 'length': len(raw.splitlines())}],
             'macros': [], 'docs': [], 'language': 'rust'}
    stack = [(tree.root_node, module, module)]
    while stack:
        node, context, prefix = stack.pop()
        if node.type == 'mod_item' and node.child_by_field_name('body') is not None:
            context += '::' + node.child_by_field_name('name').text.decode()
            prefix = context
            facts['modules'].append({'symbol': context, 'line': rust_start(node),
                                     'length': node.end_point.row + 2 - rust_start(node)})
        if node.type in RUST_FUNCTIONS:
            name = node.child_by_field_name('name')
            prefix += '::' + (name.text.decode() if name else f'closure@{node.start_point.row + 1}')
        rust_payloads(node, path, context, prefix, facts)
        stack.extend((child, context, prefix) for child in reversed(node.named_children))
    return facts


def rust_payloads(node, path, context, prefix, facts):
    if node.type in RUST_FUNCTIONS:
        facts['functions'].append(rust_function(node, path, prefix))
    if node.type in {'struct_item', 'enum_item', 'trait_item', 'impl_item'}:
        facts['classes'].append(
            {
                'symbol': node.text.decode()[:80],
                'line': node.start_point.row + 1,
            }
        )
    if node.type == "macro_invocation":
        facts["macros"].append(
            {
                "line": node.start_point.row + 1,
                "text": node.text.decode(),
            }
        )
        if node.text.startswith((b"assert!", b"assert_eq!", b"assert_ne!", b"debug_assert")):
            facts["assertions"].append(
                assertion_record(path, prefix, node.start_point.row + 1, node.text)
            )
    if node.type == "call_expression":
        name = node.child_by_field_name("function").text.decode()
        facts["calls"].append(name if "::" in name else context + "::" + name)
    rust_documentation(node, path, facts["docs"])


def rust_documentation(node, path, documents):
    if node.type not in {"line_comment", "block_comment"}:
        return None
    source = node.text.decode("utf-8")
    if not source.startswith(("///", "//!", "/**", "/*!")):
        return None
    if source.startswith(("////", "/***")):
        return None
    if node.type == "line_comment":
        text = source[3:]
    else:
        text = re.sub(r"^\s*\* ?", "", source[3:-2], flags=re.M)
    document = {
        "path": path,
        "text": text,
        "offset": node.start_point.row,
        "physical_lines": len(source.splitlines()),
    }
    if (
        documents
        and documents[-1]["offset"] + documents[-1]["physical_lines"] == document["offset"]
    ):
        documents[-1]["text"] += "\n" + document["text"]
        documents[-1]["physical_lines"] += document["physical_lines"]
    else:
        documents.append(document)
