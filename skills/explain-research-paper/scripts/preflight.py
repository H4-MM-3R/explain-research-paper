"""Static checks of scene code before a render. The code is parsed, never run. See references/preflight.md."""
from __future__ import annotations

import ast
import builtins
import contextlib
import difflib
import importlib
import importlib.util
import inspect
import os
import re
import sys
import time
import types
import typing
import warnings
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ERROR, WARNING = 'error', 'warning'
# Code that uses these names can define names and attributes that a static check does not see.
DYNAMIC_NAMES = {'exec', 'eval', 'globals', 'locals', 'vars', 'setattr', '__dict__', '__class__', '__getattr__',
                 '__getattribute__', '__setattr__', 'modules', 'import_module', '__import__'}
FILE_WRITERS = {'write', 'write_text', 'write_bytes', 'save', 'savefig', 'imwrite', 'imsave', 'dump', 'copy', 'copyfile'}
MODULE_NAMES = set(dir(builtins)) | {'__file__', '__name__', '__doc__', '__package__', '__spec__', '__loader__', '__path__',
                                     '__class__', '__annotations__', '__builtins__', '__module__', '__qualname__'}
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
# Building these objects in every frame costs milliseconds each, measured with Manim 0.22.1. Dots, lines and boxes cost much less.
SLOW_OBJECTS = (
    ('PERF_REDRAW_MATHTEX', ('SingleStringMathTex', 'MathTex', 'Tex'), 'Create it once and move it. Transform it if the expression changes.'),
    ('PERF_REDRAW_TEXT', ('Text', 'MarkupText', 'Paragraph'), 'Create it once and move it, or use Number for a changing value.'),
    ('PERF_REDRAW_NUMBER', ('DecimalNumber',), 'Use Number of visual.py with follow(), which changes only the digits.'),
    ('PERF_REDRAW_MATRIX', ('Matrix', 'Table', 'Grid'), 'Create it once and change its cells.'),
    ('PERF_UPDATER_ASSET_LOADING', ('ImageMobject', 'SVGMobject'), 'Load it once and move it.'),
)
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def local_modules(base, dotted):
    """Return the files that an import of a dotted name can load below base."""
    found, parts = set(), [p for p in dotted.split('.') if p]
    for i in range(len(parts) + 1):
        stem = base.joinpath(*parts[:i])
        found |= {p for p in ([stem / '__init__.py'] + ([stem.with_name(stem.name + '.py')] if i else [])) if p.is_file()}
    return found


# --- Installed Manim -----------------------------------------------------------

@contextlib.contextmanager
def trusted_path(job):
    """Import only installed packages: no module of the job, of these scripts or of the current directory."""
    def allowed(entry):
        path = Path(entry or '.').resolve()
        return path != SCRIPTS and path != job and not (path.is_relative_to(job) and 'site-packages' not in path.parts)
    path, directory = sys.path[:], os.getcwd()
    sys.path[:] = [os.path.abspath(p) for p in path if p and allowed(p)]
    os.chdir(SCRIPTS)  # Manim reads manim.cfg from the current directory.
    try:
        yield
    finally:
        sys.path[:] = path
        os.chdir(directory)


class Api:
    """The classes and functions of the installed Manim version. This is the only source for API rules."""

    def __init__(self, module):
        self.module, self.members, self.source = module, {}, None
        self.names = set(getattr(module, '__all__', None) or (n for n in vars(module) if not n.startswith('_')))

    @classmethod
    def load(cls, job):
        """Import Manim once for this process. Return None if that is not possible."""
        with trusted_path(job):
            try:
                module = importlib.import_module('manim')
            except Exception:  # A damaged installation is reported by the render.
                return None
        if Path(module.__file__).resolve().is_relative_to(job) and 'site-packages' not in Path(module.__file__).parts:
            raise RuntimeError(f'{module.__file__} is not an installed Manim')
        return cls(module)

    def value(self, obj):
        """Describe an object of Manim. Objects of other packages stay unknown."""
        if isinstance(obj, types.ModuleType):
            known = obj.__name__.split('.')[0] == 'manim'
        else:
            known = isinstance(obj, (type, types.FunctionType)) and str(obj.__module__).split('.')[0] == 'manim'
        return ('api', obj) if known else None

    def creates_instances(self, cls):
        """An Animation can be replaced in __new__, so its call does not prove the type."""
        return cls.__new__ is object.__new__ and type(cls).__call__ is type.__call__

    def has_member(self, cls, name):
        """Return True, False, or None if this cannot be decided."""
        key = cls, name
        if key not in self.members:
            self.members[key] = self.find_member(cls, name)
        return self.members[key]

    def find_member(self, cls, name):
        if inspect.getattr_static(cls, name, None) is not None or name in getattr(cls, '__annotations__', {}):
            return True
        try:  # Ask the real __getattr__, which accepts get_... and set_... names. No constructor runs.
            getattr(object.__new__(cls), name)
            return True
        except AttributeError:
            pass
        except Exception:
            return None
        if self.source is None:
            root = Path(getattr(self.module, '__file__', None) or os.devnull).parent
            self.source = '\n'.join(p.read_text(encoding='utf-8', errors='replace') for p in root.rglob('*.py')) if root.name == 'manim' else ''
        # Manim can also store a function in an attribute of an object.
        return None if re.search(rf'\.{re.escape(name)}\s*(?::[^=\n]+)?=(?!=)', self.source) else False

    def classes_with(self, name):
        found = {c for n in self.names if isinstance(c := getattr(self.module, n, None), type) and n == c.__name__
                 and self.value(c) and inspect.getattr_static(c, name, None) is not None}
        return [c.__name__ for c in sorted(found, key=lambda c: (name not in vars(c), len(c.__mro__), c.__name__))][:4]

    def label(self, obj):
        return f'manim.{obj.__name__}' if getattr(self.module, obj.__name__, None) is obj else f'{obj.__module__}.{obj.__qualname__}'

    @staticmethod
    def argument_problem(function, call, bound):
        """Return the message of Python for arguments that a plain function cannot accept."""
        if not isinstance(function, types.FunctionType) or hasattr(function, '__wrapped__') or hasattr(function, '__signature__'):
            return None  # A decorator can accept other arguments.
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            return None
        try:
            inspect.signature(function).bind(*[None] * (len(call.args) + bound), **{k.arg: None for k in call.keywords})
        except TypeError as e:
            return str(e)
        except ValueError:
            pass
        return None


# --- Scopes ---------------------------------------------------------------------

def bindings(node):
    """Count how often each name is bound in the scope of a module, class or function."""
    counts = {}

    def add(name):
        counts[name] = counts.get(name, 0) + 1

    def visit(n, inner):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and not inner:
            add(n.id)
        elif isinstance(n, ast.NamedExpr):
            add(n.target.id)
            visit(n.value, inner)
            return
        elif isinstance(n, (*FUNCTIONS, ast.ClassDef)):
            add(n.name)
            return
        elif isinstance(n, ast.Lambda):
            return
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for alias in n.names:
                if alias.name != '*':
                    add(alias.asname or alias.name.split('.')[0])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            add(n.name)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:
            add(n.name)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            add(n.rest)
        for child in ast.iter_child_nodes(n):
            visit(child, inner or isinstance(n, COMPREHENSIONS))

    if isinstance(node, (*FUNCTIONS, ast.Lambda)):
        for arg in ast.walk(node.args):
            if isinstance(arg, ast.arg):
                add(arg.arg)
    for statement in node.body if isinstance(node.body, list) else [node.body]:
        visit(statement, False)
    return counts


class Scope:
    """Names of one module, class or function. A missing or None value is unknown."""

    def __init__(self, module, parent=None, counts=None):
        self.module, self.parent, self.counts, self.values = module, parent, counts or {}, {}


class Definition:
    """A function or class of the job."""

    def __init__(self, node, scope, owner=None):
        self.node, self.scope, self.owner = node, scope, owner
        self.methods, self.bases, self.checked, self.subclassed = {}, [], None, False

    def chain(self):
        """Return this class and its local base classes."""
        result = [self]
        for kind, base in filter(None, self.bases):
            if kind == 'local':
                result += [d for d in base.chain() if d not in result]
        return result

    def manim_class(self):
        """Return the Manim class that this class extends, if there is only one possible answer."""
        if len(self.bases) != 1 or not self.bases[0] or self.node.keywords or self.node.decorator_list:
            return None
        kind, base = self.bases[0]
        return base.manim_class() if kind == 'local' else base if isinstance(base, type) else None

    def method(self, name):
        return next((c.methods[name] for c in self.chain() if name in c.methods), None)


class Module:
    def __init__(self, path, tree):
        self.path, self.tree = path, tree
        self.scope = Scope(self, counts=bindings(tree))
        self.open = False  # True if the module can contain names that are not visible here.
        self.done = False
        self.stars = set()
        nodes = list(ast.walk(tree))
        self.bound = set().union(*(bindings(n) for n in nodes if isinstance(n, (*FUNCTIONS, ast.Lambda, ast.ClassDef))), self.scope.counts)
        self.bound |= {n.id for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        self.volatile = {name for n in nodes if isinstance(n, (ast.Global, ast.Nonlocal)) for name in n.names}
        self.bound |= self.volatile


# --- Checker ----------------------------------------------------------------------

class Checker:
    """Follow the code that a scene certainly runs, with the types that are certain. All else stays unknown."""

    def __init__(self, job, path, class_name, api):
        self.job, self.path, self.class_name, self.load_api = job, path, class_name, api
        self.roots = [job / 'scenes', job]
        self.modules, self.findings, self.specs = {}, {}, {}
        self.conditional = False  # True for code that possibly does not run. Its findings are warnings.
        self.live, self.maybe = [], []
        self.attributes, self.used = set(), set()
        self.scene = self.owner = None
        self.frame = None  # Set while a callback is checked that Manim calls in every frame.
        self.shadowed = [p for root in self.roots for p in (root / 'manim.py', root / 'manim') if p.exists()]
        self.configured = any((d / 'manim.cfg').is_file() for d in self.roots)

    # Findings

    def report(self, code, node, message, symbol=None, object_type=None, suggestion=None, severity=ERROR, module=None, position=None):
        if self.frame and self.frame['again'] and not code.startswith('PERF_'):
            return  # The normal check of this function reports it.
        path = (module or self.current).path
        line, column = position or (getattr(node, 'lineno', 1), getattr(node, 'col_offset', 0) + 1)
        severity = WARNING if self.conditional else severity
        key = path, line, column, code
        if key not in self.findings or severity == ERROR:
            self.findings[key] = {
                'severity': severity, 'code': code, 'file': path.relative_to(self.job).as_posix(), 'line': line, 'column': column,
                'message': message, 'symbol': symbol, 'object_type': object_type, 'suggestion': suggestion}

    @contextlib.contextmanager
    def possibly(self, condition=True):
        before, self.conditional = self.conditional, self.conditional or condition
        try:
            yield
        finally:
            self.conditional = before

    @contextlib.contextmanager
    def inside(self, module, owner=None):
        before = getattr(self, 'current', None), self.owner
        self.current, self.owner = module, owner
        try:
            yield
        finally:
            self.current, self.owner = before

    def run(self):
        module = None if self.shadowed else self.load(self.path)
        if self.shadowed:  # Then no name of Manim is certain.
            self.report('LOCAL_MODULE_SHADOWS_MANIM', None, f'{self.shadowed[0].relative_to(self.job)} hides the installed Manim package. '
                        'Rename it.', 'manim', module=types.SimpleNamespace(path=self.path))
        if module:
            self.check_scene(module)
            for work, conditional in ((self.live, False), (self.maybe, True)):
                while work:
                    definition = work.pop()
                    if definition.checked is None:
                        definition.checked = conditional
                        with self.inside(definition.scope.module, definition.owner), self.possibly(conditional):
                            self.function(definition)
        dynamic = bool(self.used & DYNAMIC_NAMES)
        result = []
        for finding in self.findings.values():
            if finding['code'] == 'MANIM_UNKNOWN_METHOD' and finding['symbol'] in self.attributes:
                continue  # The job defines or assigns this attribute.
            if dynamic and finding['code'].startswith(('MANIM_', 'UNDEFINED', 'MISSING', 'UNKNOWN')):
                finding['severity'] = WARNING
            result.append(finding)
        return sorted(result, key=lambda f: (f['severity'] != ERROR, f['file'] != self.path.relative_to(self.job).as_posix(), f['file'], f['line']))

    def check_scene(self, module):
        name = self.class_name
        kind, scene = module.scope.values.get(name) or (None, None)
        numbers = re.match(r'(?:s|scene_?)?(\d+)', self.path.stem, re.I), re.match(r'\d+', name[len('Scene'):])
        others = [n.name for n in module.tree.body if isinstance(n, ast.ClassDef) and re.match(r'Scene\d', n.name)]
        if numbers[0] and numbers[1] and int(numbers[0][1]) != int(numbers[1][0]) and len(others) == 1:
            self.report('SCENE_NUMBER_MISMATCH', next(n for n in module.tree.body if isinstance(n, ast.ClassDef) and n.name == name),
                        f'The class {name} gives the scene ID, but the file name has another number.', name, severity=WARNING, module=module)
        if kind != 'local' or not isinstance(scene.node, ast.ClassDef):
            return
        self.scene = scene
        base, construct = scene.manim_class(), scene.method('construct')
        manim_scene = getattr(self.api.module, 'Scene', None) if self.api else None
        if (base and manim_scene and not issubclass(base, manim_scene)) or not (scene.node.bases or scene.node.keywords or scene.node.decorator_list):
            self.report('NOT_A_SCENE', scene.node, f'{name} does not extend a Manim Scene class.', name, module=module)
        elif base and manim_scene and not construct and 'construct' not in self.attributes and base.construct is manim_scene.construct:
            self.report('MISSING_CONSTRUCT', scene.node, f'{name} has no construct() method, so it shows nothing.', name, module=module)
        if construct and not construct.node.decorator_list:
            args = construct.node.args
            positional = args.posonlyargs + args.args
            required = len(positional) - len(args.defaults) + sum(d is None for d in args.kw_defaults)
            if required > 1 or not (positional or args.vararg):
                self.report('INVALID_CONSTRUCT', construct.node, 'construct() must accept only self.', 'construct', module=construct.scope.module)
        self.use_class(scene)
        for entry in ('setup', 'construct', 'tear_down'):
            if scene.method(entry):
                self.use(scene.method(entry))

    # Modules and imports

    def load(self, path):
        """Read a file of the job and follow its module-level code."""
        if path in self.modules:
            return self.modules[path]
        self.modules[path] = None
        place = types.SimpleNamespace(path=path)
        try:
            source = path.read_bytes()
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                tree = ast.parse(source, str(path))
                compile(source, str(path), 'exec', dont_inherit=True)  # Finds errors such as "return" outside a function.
        except SyntaxError as e:
            code = 'INVALID_INDENTATION' if isinstance(e, IndentationError) else 'SYNTAX_ERROR'
            self.report(code, None, e.msg, module=place, position=(e.lineno or 1, e.offset or 1))
            return None
        except (ValueError, OSError) as e:
            self.report('SYNTAX_ERROR', None, f'Cannot read the file: {e}', module=place)
            return None
        module = self.modules[path] = Module(path, tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                self.used.add(node.attr)
                if not isinstance(node.ctx, ast.Load):
                    self.attributes.add(node.attr)
            elif isinstance(node, ast.Name):
                self.used.add(node.id)
            elif isinstance(node, ast.ClassDef):
                self.attributes |= set(bindings(node))
            elif isinstance(node, FUNCTIONS):
                self.used.add(node.name)
            elif isinstance(node, ast.Call) and getattr(node.func, 'attr', None) == 'set':
                self.attributes |= {k.arg for k in node.keywords if k.arg}
        with self.inside(module):
            self.block(tree.body, module.scope)
        module.done = True
        return module

    @property
    def api(self):
        return None if self.shadowed else self.load_api()

    def installed(self, name):
        if name not in self.specs:
            with trusted_path(self.job):
                try:
                    # find_spec() also returns modules that this process loaded, such as these scripts.
                    self.specs[name] = (importlib.util.find_spec(name) if '.' in name else next(filter(None, (
                        finder.find_spec(name, None) for finder in sys.meta_path if hasattr(finder, 'find_spec'))), None)) is not None
                except Exception:
                    self.specs[name] = True
        return self.specs[name]

    def find_module(self, name, level=0):
        """Return ('local', file), ('api', module), or None. Report a module that does not exist."""
        roots = [self.current.path.parents[level - 1]] if level else self.roots
        parts = [p for p in name.split('.') if p]
        files = {f for root in roots for f in (root.joinpath(*parts, '__init__.py'), root.joinpath(*parts).with_suffix('.py')) if parts and f.is_file()}
        if files:
            return ('file', files.pop()) if len(files) == 1 else None
        if level or any(root.joinpath(parts[0]).exists() or root.joinpath(parts[0] + '.py').exists() for root in roots):
            return None
        if parts[0] != 'manim':
            return None if self.installed(parts[0]) else ('missing', None)
        if not self.api:
            return None
        module = self.api.module if len(parts) == 1 else sys.modules.get(name)
        return ('api', module) if module else None if self.installed(name) else ('missing', None)

    def missing_module(self, node, name):
        hint = 'This is ManimGL. Use the package manim (Manim Community).' if name.split('.')[0] in ('manimlib', 'manimgl') else None
        self.report('MISSING_MODULE', node, f'There is no module {name} in the job or in the Python environment.', name, suggestion=hint)

    def import_(self, node, scope):
        if isinstance(node, ast.Import):
            for alias in node.names:
                kind, target = self.find_module(alias.name) or (None, None)
                value = None
                if kind == 'missing':
                    self.missing_module(node, alias.name)
                elif kind == 'file':
                    module = self.load(target)
                    value = ('module', module) if module and (alias.asname or '.' not in alias.name) else None
                elif kind == 'api':
                    value = ('api', target if alias.asname else self.api.module)
                scope.values[alias.asname or alias.name.split('.')[0]] = value
            return
        name = node.module or ''
        kind, target = self.find_module(name, node.level) or (None, None)
        module = self.load(target) if kind == 'file' else None
        if kind == 'missing':
            self.missing_module(node, name)
        for alias in node.names:
            value = None
            if alias.name == '*':
                self.star_import(scope, kind, target, module)
                continue
            if kind == 'api':
                if hasattr(target, alias.name):
                    value = self.api.value(getattr(target, alias.name))
                elif not self.installed(f'{target.__name__}.{alias.name}'):
                    self.unknown_symbol(alias, target, alias.name)
            elif module and module.done:
                value = self.member(module, alias.name)
                if not self.has_name(module, alias.name) and not local_modules(target.parent, alias.name):
                    self.report('UNKNOWN_LOCAL_NAME', alias, f'{target.relative_to(self.job)} does not define {alias.name}.', alias.name)
            scope.values[alias.asname or alias.name] = value

    def star_import(self, scope, kind, target, module):
        here = scope.module
        if kind == 'api':
            names = set(getattr(target, '__all__', None) or (n for n in vars(target) if not n.startswith('_')))
            values = {n: self.api.value(getattr(target, n, None)) for n in names}
        elif module and module.done and '__all__' not in module.bound:
            names = {n for n in {*module.scope.counts, *module.stars} if not n.startswith('_')}
            values = {n: self.member(module, n) for n in names}
            here.open |= module.open
        else:  # An unknown module can replace every name.
            here.open = True
            scope.values.clear()
            return
        here.stars |= names
        scope.values.update(values)

    def has_name(self, module, name):
        return module.open or name in module.bound or name in module.stars or name in MODULE_NAMES or '__getattr__' in module.bound

    def member(self, module, name):
        """Return the value of a module-level name that other code sees later."""
        if module.scope.counts.get(name, 0) > 1 or name in module.volatile:
            return None
        return module.scope.values.get(name)

    def unknown_symbol(self, node, module, name):
        close = difflib.get_close_matches(name, sorted(self.api.names), 1, 0.8)
        self.report('MANIM_UNKNOWN_SYMBOL', node, f'{module.__name__} has no {name} in the installed Manim version.', name,
                    suggestion=f'A similar name is {close[0]}.' if close else None)

    # Statements

    def block(self, statements, scope):
        """Follow statements in order. After a possible early exit, the rest is conditional."""
        with self.possibly(False):
            for node in statements:
                self.statement(node, scope)
                if isinstance(node, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                    return
                if isinstance(node, (ast.If, ast.Try, ast.With, ast.Match, ast.For, ast.While)) and self.can_exit(node):
                    self.conditional = True

    def can_exit(self, node):
        loop = isinstance(node, (ast.For, ast.While))
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Return) or (not loop and isinstance(child, (ast.Break, ast.Continue))):
                return True
            if not isinstance(child, (*FUNCTIONS, ast.ClassDef, ast.expr)) and self.can_exit(child):
                return True
        return False

    def forget(self, nodes, scope):
        """Names that a branch or loop binds have no certain value."""
        for name in bindings(types.SimpleNamespace(body=list(nodes))):
            scope.values[name] = None

    def branch(self, nodes, scope, conditional=True):
        self.forget(nodes, scope) if not conditional else None
        before = dict(scope.values)
        with self.possibly(conditional):
            self.block(nodes, scope)
        scope.values = before
        self.forget(nodes, scope)

    def statement(self, node, scope):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            self.import_(node, scope)
        elif isinstance(node, FUNCTIONS):
            for child in [*node.decorator_list, *node.args.defaults, *filter(None, node.args.kw_defaults)]:
                self.visit(child, scope)
            scope.values[node.name] = None if node.decorator_list else ('local', Definition(node, scope, self.owner))
        elif isinstance(node, ast.ClassDef):
            self.class_(node, scope)
        elif isinstance(node, ast.Assign):
            value = self.visit(node.value, scope)
            for target in node.targets:
                self.assign(target, value, scope)
        elif isinstance(node, ast.AnnAssign):
            if node.value:
                self.assign(node.target, self.visit(node.value, scope), scope)
        elif isinstance(node, ast.AugAssign):
            self.visit(node.value, scope)
            self.assign(node.target, None, scope)
        elif isinstance(node, ast.If):
            self.visit(node.test, scope)
            self.branch(node.body, scope)
            self.branch(node.orelse, scope)
            self.forget(node.body, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            self.visit(node.iter, scope)
            self.assign(node.target, None, scope)
            self.branch(node.body, scope, conditional=False)
            self.branch(node.orelse, scope)
            self.assign(node.target, None, scope)
        elif isinstance(node, ast.While):
            self.forget(node.body, scope)
            self.visit(node.test, scope)
            self.branch(node.body, scope)
            self.branch(node.orelse, scope)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            quiet = False
            for item in node.items:
                self.visit(item.context_expr, scope)
                quiet |= 'suppress' in ast.dump(item.context_expr)
                if item.optional_vars:
                    self.assign(item.optional_vars, None, scope)
            if quiet:
                self.branch(node.body, scope)
            else:
                self.block(node.body, scope)
        elif isinstance(node, (ast.Try, getattr(ast, 'TryStar', ast.Try))):
            self.branch(node.body, scope, conditional=bool(node.handlers))
            for part in (*(h.body for h in node.handlers), node.orelse):
                self.branch(part, scope)
            self.block(node.finalbody, scope)
            self.forget([node], scope)
        elif isinstance(node, ast.Match):
            self.visit(node.subject, scope)
            for case in node.cases:
                self.forget([case], scope)
                self.branch(case.body, scope)
            self.forget(node.cases, scope)
        elif isinstance(node, ast.Assert):
            self.visit(node.test, scope)
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                self.assign(target, None, scope)
        else:  # Expr, Return, Raise and statements without names.
            for child in ast.iter_child_nodes(node):
                self.visit(child, scope)

    def assign(self, target, value, scope):
        if isinstance(target, ast.Name):
            scope.values[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            known = value and value[0] == 'tuple' and len(value[1]) == len(target.elts) and not any(
                isinstance(e, ast.Starred) for e in target.elts)
            for i, element in enumerate(target.elts):
                self.assign(element, value[1][i] if known else None, scope)
        elif isinstance(target, ast.Starred):
            self.assign(target.value, None, scope)
        elif isinstance(target, (ast.Attribute, ast.Subscript)):
            for child in ast.iter_child_nodes(target):
                self.visit(child, scope)

    def class_(self, node, scope):
        definition = Definition(node, scope, self.owner)
        for child in [*node.decorator_list, *(k.value for k in node.keywords)]:
            self.visit(child, scope)
        for base in node.bases:  # A base class alone does not run its methods.
            value = self.visit(base, scope, use=False)
            definition.bases.append(value if value and value[0] in ('local', 'api') else None)
            if value and value[0] == 'local':
                value[1].subclassed = True
        body = Scope(scope.module, scope, bindings(node))
        owner, self.owner = self.owner, definition
        self.block(node.body, body)
        self.owner = owner
        definition.methods = {n: v[1] for n, v in body.values.items() if v and v[0] == 'local' and isinstance(v[1].node, FUNCTIONS)}
        for method in definition.methods.values():
            method.scope = Scope(scope.module, scope)  # Methods do not see the names of the class.
        scope.values[node.name] = ('local', definition)

    # Functions of the job

    def use(self, definition):
        if definition.checked is None or definition.checked and not self.conditional:
            (self.maybe if self.conditional else self.live).append(definition)

    def use_class(self, definition):
        if definition.method('__init__'):
            self.use(definition.method('__init__'))

    def function(self, definition):
        node, owner = definition.node, definition.owner
        scope = Scope(definition.scope.module, definition.scope, bindings(node))
        if owner and owner.methods.get(node.name) is definition and node.args.args:
            root = self.scene if self.scene and owner in self.scene.chain() else None if owner.subclassed else owner
            scope.values[node.args.args[0].arg] = ('self', root) if root else None
        self.block(node.body, scope)

    # Expressions

    def lookup(self, name, scope):
        """Return the value of a name. Code in functions runs later, so there a name needs only one binding."""
        current, outer = scope, False
        while current:
            if name in current.counts or (not current.parent and name in current.values):
                if outer and (current.counts.get(name, 0) > 1 or name in current.module.volatile):
                    return None
                return current.values.get(name)
            outer, current = True, current.parent
        return None

    def visit(self, node, scope, use=True):
        """Check an expression. Return what is certain about its value."""
        if isinstance(node, ast.Name):
            value = self.lookup(node.id, scope)
            module = scope.module
            if value is None and isinstance(node.ctx, ast.Load) and not self.has_name(module, node.id) and not self.uncertain_names():
                self.undefined_name(node)
            if value and value[0] == 'local' and use:
                (self.use_class if isinstance(value[1].node, ast.ClassDef) else self.use)(value[1])
            return value
        if isinstance(node, ast.Attribute):
            return self.attribute(node, scope, use)
        if isinstance(node, ast.Call):
            return self.call(node, scope)
        if isinstance(node, ast.Tuple):
            values = [self.visit(e, scope) for e in node.elts]
            return None if any(isinstance(e, ast.Starred) for e in node.elts) else ('tuple', values)
        if isinstance(node, ast.NamedExpr):
            value = self.visit(node.value, scope)
            scope.values[node.target.id] = None  # The expression around it can be skipped.
            return value
        if isinstance(node, ast.IfExp):
            self.visit(node.test, scope)
            with self.possibly():
                first, second = self.visit(node.body, scope), self.visit(node.orelse, scope)
            return first if first == second else None
        if isinstance(node, ast.BoolOp):
            self.visit(node.values[0], scope)
            with self.possibly():
                for value in node.values[1:]:
                    self.visit(value, scope)
            return None
        if isinstance(node, ast.Lambda):
            for child in [*node.args.defaults, *filter(None, node.args.kw_defaults)]:
                self.visit(child, scope)
            self.visit(node.body, Scope(scope.module, scope, bindings(node)))
            return None
        if isinstance(node, COMPREHENSIONS):
            self.comprehension(node, scope)
            return None
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self.visit(child, scope)
            elif isinstance(child, ast.keyword):
                self.visit(child.value, scope)
        return None

    def comprehension(self, node, scope):
        inner = Scope(scope.module, scope, {n.id: 1 for g in node.generators for n in ast.walk(g.target) if isinstance(n, ast.Name)})
        for generator in node.generators:
            self.visit(generator.iter, inner)
            for test in generator.ifs:
                self.visit(test, inner)
        with self.possibly(any(g.ifs for g in node.generators)):
            for part in ('elt', 'key', 'value'):
                if getattr(node, part, None):
                    self.visit(getattr(node, part), inner)

    def uncertain_names(self):
        return self.configured  # A manim.cfg file can load plugins, which add names.

    def undefined_name(self, node):
        manim = bool(self.current.stars & {'Mobject', 'VMobject'})
        close = difflib.get_close_matches(node.id, sorted(self.current.bound | self.current.stars), 1, 0.8)
        self.report('UNDEFINED_NAME', node, f'{node.id} is not defined' + (' in this file or in the installed Manim version.' if manim else ' in this file.'),
                    node.id, suggestion=f'A similar name is {close[0]}.' if close else None)

    def attribute(self, node, scope, use=True):
        base = self.visit(node.value, scope)
        kind, target = base or (None, None)
        if kind == 'module' and target.done:
            if not self.has_name(target, node.attr) and not local_modules(target.path.parent, node.attr):
                self.report('UNKNOWN_LOCAL_NAME', node, f'{target.path.relative_to(self.job)} does not define {node.attr}.', node.attr)
            value = self.member(target, node.attr)
            if value and value[0] == 'local' and use:
                (self.use_class if isinstance(value[1].node, ast.ClassDef) else self.use)(value[1])
            return value
        if kind == 'api' and isinstance(target, types.ModuleType):
            if hasattr(target, node.attr):
                return self.api.value(getattr(target, node.attr))
            if node.attr not in self.attributes and not self.configured and not self.installed(f'{target.__name__}.{node.attr}'):
                self.unknown_symbol(node, target, node.attr)
            return None
        if kind == 'self':
            method = target.method(node.attr)
            if method:
                self.use(method)
                return None
            cls = target.manim_class()
            return ('method', (cls, node.attr, base)) if cls and self.api else None
        if kind == 'instance':
            return 'method', (target, node.attr, base)
        if self.owner and isinstance(node.value, ast.Call) and getattr(node.value.func, 'id', None) == 'super':
            with self.possibly():
                for definition in (self.scene or self.owner).chain():
                    if node.attr in definition.methods:
                        self.use(definition.methods[node.attr])
        return None

    def call(self, node, scope):
        function = self.visit(node.func, scope)
        kind, target = function or (None, None)
        callback = (kind == 'api' and getattr(target, '__name__', '') == 'always_redraw' or getattr(node.func, 'attr', '') == 'add_updater'
                    or kind == 'local' and target.node.name == 'follow')
        for child in [*node.args, *(k.value for k in node.keywords)]:
            if callback and isinstance(child, ast.Lambda):
                with self.each_frame():
                    self.visit(child, scope)
                continue
            value = self.visit(child, scope)
            if callback and isinstance(child, ast.Name) and value and value[0] == 'local' and isinstance(value[1].node, FUNCTIONS):
                self.follow_callback(value[1])
        if self.frame:
            self.slow_call(node, function)
        if isinstance(node.func, ast.Name) and node.func.id == 'open' and function is None and 'open' not in self.current.bound | self.current.stars:
            mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == 'mode'), None)
            if mode is None or isinstance(mode, ast.Constant) and str(mode.value).startswith('r'):
                self.asset(node, ())
        kind, target = function or (None, None)
        if kind == 'api' and isinstance(target, type):
            self.arguments(node, target, inspect.getattr_static(target, '__init__', None), 1, target.__new__ is object.__new__)
            if target.__name__ in ('SVGMobject', 'ImageMobject'):
                self.asset(node, ('.svg',) if target.__name__ == 'SVGMobject' else ('.jpg', '.jpeg', '.png', '.gif', '.ico'))
            return ('instance', target) if self.api.creates_instances(target) else None
        if kind == 'api' and isinstance(target, types.FunctionType):
            self.arguments(node, target, target, 0)
        if kind == 'method':
            cls, name, base = target
            if self.api.has_member(cls, name) is False:
                self.unknown_method(node, cls, name)
                return None
            member = inspect.getattr_static(cls, name, None)
            if isinstance(member, types.FunctionType) and name not in self.attributes:
                self.arguments(node, member, member, 1, label=f'{cls.__name__}.{name}')
                if member.__annotations__.get('return') in ('Self', typing.__dict__.get('Self', 'Self')):
                    return base
        return None

    @contextlib.contextmanager
    def each_frame(self, again=False, site=None):
        before, self.frame = self.frame, {'again': again or bool(self.frame and self.frame['again']), 'site': site,
                                          'depth': self.frame['depth'] + 1 if self.frame else 0}
        try:
            yield
        finally:
            self.frame = before

    def follow_callback(self, definition, site=None):
        """Read a function of the job once more, as part of a callback."""
        with self.inside(definition.scope.module, definition.owner), self.each_frame(again=True, site=site):
            if self.frame['depth'] < 4:
                self.function(definition)

    def slow_call(self, node, function):
        """Warn about objects that a callback builds again in every frame. A slow scene is still a valid scene."""
        kind, target = function or (None, None)
        module, place = self.frame['site'] or (self.current, node)
        name = target.__name__ if kind == 'api' and isinstance(target, type) else target.node.name if kind == 'local' else None
        if kind == 'local' and isinstance(target.node, FUNCTIONS):
            self.follow_callback(target, (module, place))
            return
        parents = {c.__name__ for c in target.__mro__} if kind == 'api' and isinstance(target, type) else {name}
        found = next(((code, advice) for code, names, advice in SLOW_OBJECTS if parents & set(names)), None)
        if kind == 'method' and target[1] in ('plot', 'plot_parametric_curve'):
            name, found = f'{target[0].__name__}.{target[1]}', ('PERF_REDRAW_PLOT', 'Calculate the points with NumPy and use set_points_as_corners().')
        elif getattr(node.func, 'id', '') == 'open' and not function:
            name, found = 'open', ('PERF_UPDATER_FILE_IO', 'Read the file once, before the animation.')
        if found:
            self.report(found[0], place, f'{name} is built or read again in every frame. This can make the render slow.', name,
                        suggestion=found[1], severity=WARNING, module=module)

    def unknown_method(self, node, cls, name):
        function = node.func
        others = self.api.classes_with(name)
        close = difflib.get_close_matches(name, [n for n in dir(cls) if not n.startswith('_')], 1, 0.8)
        suggestion = f'{cls.__name__} has {close[0]}().' if close else f'Classes with {name}(): {", ".join(others)}.' if others else None
        self.report('MANIM_UNKNOWN_METHOD', node, f'{cls.__name__} has no {name}() in the installed Manim version.', name,
                    self.api.label(cls), suggestion, position=(function.end_lineno, function.end_col_offset - len(name.encode()) + 1))

    def arguments(self, node, target, function, bound, plain=True, label=None):
        problem = self.api.argument_problem(function, node, bound) if plain else None
        if problem:
            self.report('MANIM_INVALID_ARGUMENTS', node, f'{label or target.__name__}(): {problem}.', label or target.__name__,
                        self.api.label(target) if isinstance(target, type) else None)

    def asset(self, node, extensions):
        """Check a constant relative path. Manim runs in the job directory."""
        value = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg in ('file_name', 'filename_or_array', 'file')), None)
        if not isinstance(value, ast.Constant) or not isinstance(value.value, str) or not value.value or len(value.value) > 500:
            return
        name = value.value
        if Path(name).is_absolute() or name.startswith('~') or '\0' in name or (extensions and (self.configured or 'assets_dir' in self.attributes)):
            return
        if not any((self.job / (name + e)).exists() for e in ('', *extensions)):
            self.report('MISSING_FILE', value, f'There is no file {name} in the job directory, where Manim runs.', name,
                        severity=WARNING if self.used & FILE_WRITERS else ERROR)


# --- Results -------------------------------------------------------------------

class ApiLoader:
    """Import Manim at the first use and keep it for all scenes."""

    def __init__(self, job):
        self.job, self.loaded, self.api, self.load_ms = job, False, None, None

    def __call__(self):
        if not self.loaded:
            began = time.monotonic()
            self.api, self.loaded = Api.load(self.job), True
            self.load_ms = round((time.monotonic() - began) * 1000)
        return self.api


def check(job, scene, path, class_name, api):
    """Return the findings for one scene, errors first."""
    checker = Checker(job, path, class_name, api)
    try:
        findings = checker.run()
    except Exception as e:  # A defect of this check must not stop a valid scene. Certain syntax errors stay.
        findings = [f for f in checker.findings.values() if f['code'] in ('SYNTAX_ERROR', 'INVALID_INDENTATION')]
        findings.append({'severity': WARNING, 'code': 'CHECK_INCOMPLETE', 'file': path.relative_to(job).as_posix(), 'line': 1, 'column': 1,
                         'message': f'The static check stopped: {type(e).__name__}: {e}', 'symbol': None, 'object_type': None, 'suggestion': None})
    return [{'scene_id': scene, **f} for f in findings]


def describe(finding):
    """Format one finding for the terminal and the log."""
    lines = [f"{finding['severity'].upper()} {finding['code']}", f"  Scene {finding['scene_id']}, {finding['file']}:{finding['line']}:{finding['column']}",
             f"  {finding['message']}"]
    if finding['object_type']:
        lines.append(f"  Object type: {finding['object_type']}")
    if finding['suggestion']:
        lines.append(f"  {finding['suggestion']}")
    return '\n'.join(lines)
