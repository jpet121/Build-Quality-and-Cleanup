import ast
from itertools import chain
from operator import methodcaller
import symtable

from common import assertion_record

CONTROL = (
    ast.If,
    ast.IfExp,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.ExceptHandler,
    ast.Match,
)
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def record_scope_boundary(visitor, node):
    visitor.excluded_scopes.append({
        'node_type': type(node).__name__,
        'start_line': node.lineno,
        'end_line': node.end_lineno,
    })


class PythonMetrics(ast.NodeVisitor):
    def __init__(self, function, lines):
        self.branches = 1
        self.depth = 0
        self.nesting = 0
        self.excluded_scopes = []
        self.generic_visit(function)
        decorators = getattr(function, 'decorator_list', [])
        self.start = min([function.lineno] + [item.lineno for item in decorators])
        self.end = function.end_lineno
        if isinstance(function, ast.Lambda):
            return
        first = function.body[0]
        if first.lineno == function.lineno:
            return
        first_line = lines[first.lineno - 1].expandtabs(8)
        body_indent = len(first_line) - len(first_line.lstrip())
        for number, raw in enumerate(lines[self.end:], self.end + 1):
            line = raw.expandtabs(8)
            stripped = line.lstrip()
            if not stripped:
                continue
            if not stripped.startswith('#'):
                break
            indentation = len(line) - len(stripped)
            if indentation < body_indent:
                break
            self.end = number

    def generic_visit(self, node):
        increment = int(isinstance(node, CONTROL))
        if isinstance(node, COMPREHENSIONS):
            increment += len(node.generators)
        decisions = (ast.For, ast.AsyncFor, ast.IfExp, ast.ExceptHandler, ast.comprehension)
        self.branches += int(isinstance(node, decisions))
        if isinstance(node, ast.BoolOp):
            self.branches += len(node.values) - 1
        if isinstance(node, ast.While):
            unconditional = isinstance(node.test, ast.Constant) and node.test.value is True
            self.branches += int(not unconditional)
        if isinstance(node, ast.comprehension):
            self.branches += len(node.ifs)
        if isinstance(node, ast.Match):
            alternatives = max(0, len(node.cases) - 1)
            self.branches += alternatives
            self.branches += sum(case.guard is not None for case in node.cases)
        # A failed child must not leave a reused visitor inside a deeper branch.
        previous = self.depth
        self.depth = previous + increment
        self.nesting = max(self.nesting, self.depth)
        try:
            super().generic_visit(node)
        finally:
            self.depth = previous

    visit_FunctionDef = record_scope_boundary
    visit_AsyncFunctionDef = record_scope_boundary
    visit_Lambda = record_scope_boundary
    visit_ClassDef = record_scope_boundary

    def visit_If(self, node):
        # Python places both elif and an explicit nested if in orelse.
        # Only an arm at the same indentation belongs to this chain.
        previous = self.depth
        self.depth = previous + 1
        self.nesting = max(self.nesting, self.depth)
        try:
            while True:
                self.branches += 1
                self.visit(node.test)
                for child in node.body:
                    self.visit(child)
                if not node.orelse:
                    break
                first = node.orelse[0]
                chained = all((len(node.orelse) == 1,
                               isinstance(first, ast.If),
                               first.col_offset == node.col_offset))
                if not chained:
                    break
                node = first
            for child in node.orelse:
                self.visit(child)
        finally:
            self.depth = previous


class BindingReads(ast.NodeVisitor):
    def __init__(self, function, tables):
        self.loaded = set()
        self.shadowed = set()
        self.excluded_scopes = []
        arguments = list(
            chain(function.args.posonlyargs, function.args.args, function.args.kwonlyargs)
        )
        arguments.extend(filter(None, (function.args.vararg, function.args.kwarg)))
        identity = (getattr(function, "name", "lambda"), function.lineno)
        candidates = tables.get(identity, [])
        body = function.body if isinstance(function.body, list) else [function.body]
        for statement in body:
            self.visit(statement)
        for table in candidates:
            local = filter(methodcaller("is_referenced"), table.get_symbols())
            child_symbols = chain.from_iterable(
                map(methodcaller("get_symbols"), table.get_children())
            )
            captured = filter(methodcaller("is_free"), child_symbols)
            self.loaded.update(map(methodcaller("get_name"), chain(local, captured)))
        self.facts = {
            "arguments": [item.arg for item in arguments],
            "unused": [item.arg for item in arguments if item.arg not in self.loaded],
            "ambiguous_bindings": len(candidates) != 1,
            "binding_scope_boundaries": self.excluded_scopes,
        }

    visit_FunctionDef = record_scope_boundary
    visit_AsyncFunctionDef = record_scope_boundary
    visit_Lambda = record_scope_boundary
    visit_ClassDef = record_scope_boundary

    def visit_scoped_read(self, node):
        if isinstance(node, ast.Name):
            loaded = isinstance(node.ctx, ast.Load)
            if all((loaded, node.id not in self.shadowed)):
                self.loaded.add(node.id)
            return
        previous = self.shadowed
        for generator in node.generators:
            self.visit(generator.iter)
            bound = {item.id for item in ast.walk(generator.target) if isinstance(item, ast.Name)}
            self.shadowed = self.shadowed | bound
            for condition in generator.ifs:
                self.visit(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.shadowed = previous

    visit_Name = visit_scoped_read
    visit_ListComp = visit_scoped_read
    visit_SetComp = visit_scoped_read
    visit_DictComp = visit_scoped_read
    visit_GeneratorExp = visit_scoped_read


class PythonFacts(ast.NodeVisitor):
    def __init__(self, raw, path):
        self.path = path
        self.lines = raw.splitlines()
        self.prefix = ""
        tree = ast.parse(raw, filename=path)
        self.tables = {}
        pending = [symtable.symtable(raw, path, "exec")]
        while pending:
            table = pending.pop()
            identity = (table.get_name(), table.get_lineno())
            self.tables.setdefault(identity, []).append(table)
            pending.extend(table.get_children())
        self.facts = {
            "path": path,
            "functions": [],
            "imports": {},
            "assertions": [],
            "classes": [],
            "calls": [],
            "docs": [],
            "language": "python",
            "modules": [{"symbol": path, "line": 1, "length": len(raw.splitlines())}],
            "dead_lines": [],
        }
        self.visit(tree)

    def generic_visit(self, node):
        if isinstance(node, ast.ClassDef):
            self.facts["classes"].append({"symbol": self.prefix, "line": node.lineno})
        assertion = isinstance(node, ast.Assert)
        if isinstance(node, ast.Call):
            call = ast.unparse(node.func)
            if call.startswith("self."):
                call = self.prefix.rsplit(".", 1)[0] + call[4:]
            self.facts["calls"].append(call)
            assertion = getattr(node.func, 'attr', '').startswith("assert")
        if assertion:
            expression = ast.dump(node, include_attributes=False)
            self.facts["assertions"].append(
                assertion_record(self.path, self.prefix, node.lineno, expression)
            )
        # Scan only the direct statement list. Nested scopes have their own terminators.
        terminators = (ast.Return, ast.Raise, ast.Break, ast.Continue)
        body = getattr(node, "body", None)
        if isinstance(body, list):
            terminal = False
            for statement in body:
                if terminal:
                    self.facts["dead_lines"].append(statement.lineno)
                terminal |= isinstance(statement, terminators)
        super().generic_visit(node)

    def visit(self, node):
        previous = self.prefix
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            name = getattr(node, "name", f"lambda@{node.lineno}")
            self.prefix = (previous + "." + name).strip(".")
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            documentation = ast.get_docstring(node, clean=False)
            if documentation is not None:
                literal = node.body[0].value
                self.facts["docs"].append(
                    {
                        "path": self.path,
                        "text": documentation,
                        "offset": literal.lineno - 1,
                        "physical_lines": literal.end_lineno - literal.lineno + 1,
                    }
                )
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = getattr(node, "module", "") or ""
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                self.facts["imports"][name] = (module + "." + alias.name).strip(".")
        try:
            return super().visit(node)
        finally:
            self.prefix = previous

    def visit_FunctionDef(self, node):
        metrics = PythonMetrics(node, self.lines)
        bindings = BindingReads(node, self.tables)
        function = {
            "path": self.path,
            "symbol": self.prefix,
            "line": metrics.start,
            "end": metrics.end,
            "length": metrics.end - metrics.start + 1,
            "complexity": metrics.branches,
            "nesting": metrics.nesting,
            'metric_scope_boundaries': metrics.excluded_scopes,
            **bindings.facts,
        }
        self.facts["functions"].append(function)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef
