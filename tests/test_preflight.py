"""Tests for the skill's scripts/preflight.py. The rules run against a small stand-in for Manim and, if possible, the real one."""
import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import test_render
from test_render import SCRIPTS, preflight, render, runlog, video

HAS_MANIM = importlib.util.find_spec('manim') is not None
FAKE_MANIM = '''
class Mobject:
    def __getattr__(self, name):
        if name.startswith(('get_', 'set_')):
            return lambda *args: None
        raise AttributeError(name)
    @property
    def animate(self): ...
    def __init__(self, **kwargs): ...
    def shift(self, *vectors) -> 'Self': ...
    def next_to(self, other, direction=None, buff=0.25) -> 'Self': ...
    def add_updater(self, function, index=None) -> 'Self': ...
    def get_center(self) -> 'Point3D': ...
    def become(self, mobject) -> 'Self': ...
class VMobject(Mobject):
    def set_points_as_corners(self, points) -> 'Self': ...
    def set_fill(self, color=None, opacity=None) -> 'Self': ...
class TipableVMobject(VMobject):
    def add_tip(self, tip=None, tip_length=None, tip_width=None) -> 'Self': ...
class Line(TipableVMobject):
    def __init__(self, *args, **kwargs): ...
class Arrow(Line):
    def __init__(self, *args, buff=0.25, **kwargs): ...
class Square(VMobject): ...
class VGroup(VMobject):
    def __init__(self, *mobjects, **kwargs): ...
    def add(self, *mobjects) -> 'Self': ...
class Text(VMobject):
    def __init__(self, text, font_size=48, **kwargs): ...
class MathTex(VMobject):
    def __init__(self, *strings, **kwargs): ...
class DecimalNumber(VMobject):
    def __init__(self, number=0, **kwargs): ...
class Matrix(VMobject):
    def __init__(self, matrix, **kwargs): ...
class Dot(VMobject):
    def __init__(self, point=None, **kwargs): ...
class Axes(VGroup):
    def plot(self, function, x_range=None, **kwargs) -> 'ParametricFunction': ...
class SVGMobject(VMobject):
    def __init__(self, file_name=None, **kwargs): ...
class ValueTracker(Mobject):
    def __init__(self, value=0, **kwargs): ...
    def get_value(self): ...
class Animation:
    def __new__(cls, *args, **kwargs): return object.__new__(cls)
class Create(Animation): ...
class Scene:
    def construct(self): ...
    def add(self, *mobjects) -> 'Self': ...
    def play(self, *animations, **kwargs) -> None: ...
    def wait(self, duration=1.0) -> None: ...
class MovingCameraScene(Scene): ...
def always_redraw(function): ...
LEFT = RIGHT = UP = DOWN = ORIGIN = 0
BLUE = RED = 'x'
'''


class CheckCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='pre flight ')
        self.addCleanup(temporary.cleanup)
        self.job = Path(temporary.name).resolve() / 'job'
        (self.job / 'scenes').mkdir(parents=True)

    def api(self):
        module = types.ModuleType('manim')
        exec(FAKE_MANIM, module.__dict__)
        module.__path__ = []  # A package without submodules.
        patch = mock.patch.dict(sys.modules, manim=module)
        patch.start()
        self.addCleanup(patch.stop)
        return preflight.Api(module)

    def write(self, name, text):
        path = self.job / 'scenes' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
        return path

    def check(self, source, name='07.py', scene='07'):
        api = self.api()
        return preflight.check(self.job, scene, self.write(name, source), f'Scene{scene}', lambda: api)

    def body(self, body, header='from manim import *'):
        """Check statements in construct()."""
        return self.check(f'{header}\nclass Scene07(Scene):\n    def construct(self):\n' + textwrap.indent(textwrap.dedent(body).strip('\n'), ' ' * 8) + '\n')

    def codes(self, findings, severity='error'):
        return [f['code'] for f in findings if f['severity'] == severity]

    def assert_error(self, code, findings, line=None, symbol=None):
        self.assertEqual(self.codes(findings), [code], findings)
        if line:
            self.assertEqual(findings[0]['line'], line)
        if symbol:
            self.assertEqual(findings[0]['symbol'], symbol)


class RuleTest(CheckCase):
    def test_python_errors(self):
        self.assert_error('SYNTAX_ERROR', self.check('class Scene07(Scene):\n    x = (\n'), 2)
        self.assert_error('INVALID_INDENTATION', self.check('class Scene07:\n  def f(self):\n  pass\n'), 3)
        self.assert_error('SYNTAX_ERROR', self.check('class Scene07: pass\nreturn 1\n'), 2)

    def test_scene_contract(self):
        head = 'from manim import *\n'
        self.assert_error('NOT_A_SCENE', self.check(head + 'class Scene07(VGroup):\n    def construct(self): pass\n'))
        self.assert_error('NOT_A_SCENE', self.check(head + 'class Scene07:\n    def construct(self): pass\n'))
        self.assert_error('MISSING_CONSTRUCT', self.check(head + 'class Scene07(Scene):\n    def constuct(self): pass\n'))
        self.assert_error('INVALID_CONSTRUCT', self.check(head + 'class Scene07(Scene):\n    def construct(self, x): pass\n'))
        self.assertEqual(self.check(head + 'class Base(Scene):\n    def construct(self): pass\nclass Scene07(Base): pass\n'), [])
        self.assertEqual(self.codes(self.check(head + 'class Scene08(Scene):\n    def construct(self): pass\n', 's07_x.py', '08'), 'warning'),
                         ['SCENE_NUMBER_MISMATCH'])

    def test_imports_and_files(self):
        self.assert_error('MISSING_MODULE', self.body('pass', 'from manim import *\nfrom helpers_xyz import a'), 2, 'helpers_xyz')
        self.assert_error('MISSING_MODULE', self.body('pass', 'from manim import *\nimport render'), 2, 'render')
        self.write('helpers.py', 'def a(): pass\n')
        self.assertEqual(self.body('a()', 'from manim import *\nfrom helpers import a\nimport json, os.path'), [])
        self.assert_error('UNKNOWN_LOCAL_NAME', self.body('pass', 'from manim import *\nfrom helpers import b'), 2, 'b')
        self.assert_error('MISSING_FILE', self.body('SVGMobject("logo.svg")'), 4)
        self.assert_error('MISSING_FILE', self.body('open("data.json").read()'), 4)
        for name in ('logo.svg', 'data.json'):
            (self.job / name).write_text('x')
        self.assertEqual(self.body('SVGMobject("logo"); open("data.json"); open(NAME); SVGMobject("/x/y.svg")',
                                   'from manim import *\nNAME = "none"'), [])
        self.write('helpers.py', 'def a(:\n')
        broken = self.body('pass', 'from manim import *\nfrom helpers import a')
        self.assert_error('SYNTAX_ERROR', broken, 1)
        self.assertEqual(broken[0]['file'], 'scenes/helpers.py')

    def test_unknown_method_is_found_through_common_patterns(self):
        for header, body in (
                ('from manim import *', 'x = VMobject()\nx.add_tip()'),
                ('from manim import *', 'x = VMobject().set_points_as_corners([LEFT, RIGHT])\nx.add_tip()'),
                ('from manim import *', 'VMobject().add_tip()'),
                ('from manim import *', 'a = VMobject()\nb = a\nb.add_tip()'),
                ('from manim import *', 'a, b = Square(), VMobject()\nb.shift(UP).add_tip()'),
                ('from manim import *', 'for i in range(3):\n    x = VMobject()\n    x.add_tip()'),
                ('from manim import *', 'x = VMobject()\nself.play(Create(x), [x.add_tip() for i in range(2)])'),
                ('from manim import *', 'x = VMobject()\nalways_redraw(lambda: x.add_tip())'),
                ('from manim import *', 'with open("/dev/null") as f:\n    VMobject().add_tip()'),
                ('from manim import Scene, VMobject as V', 'x = V()\nx.add_tip()'),
                ('import manim as mn\nScene = mn.Scene', 'x = mn.VMobject()\nx.add_tip()'),
                ('import manim\nfrom manim import Scene', 'manim.VMobject().add_tip()')):
            with self.subTest(header=header, body=body):
                findings = self.body(body, header)
                self.assert_error('MANIM_UNKNOWN_METHOD', findings, symbol='add_tip')
                self.assertEqual(findings[0]['object_type'], 'manim.VMobject')
                self.assertIn('TipableVMobject', findings[0]['suggestion'])

    def test_unknown_method_in_code_that_the_scene_uses(self):
        self.write('common.py', '''
            from manim import *
            def bent(points):
                path = VMobject()
                return path.add_tip()
            class Lesson(Scene):
                def say(self):
                    bent([])
            ''')
        scene = 'from common import *\nclass Scene07(Lesson):\n    def construct(self):\n        '
        findings = self.check(scene + 'self.say()\n')
        self.assert_error('MANIM_UNKNOWN_METHOD', findings, 5)
        self.assertEqual(findings[0]['file'], 'scenes/common.py')
        self.assertEqual(self.check(scene + 'self.wait()\n'), [], 'an unused helper cannot stop this scene')
        self.assert_error('MANIM_UNKNOWN_METHOD', self.check(scene + 'self.embed_all()\n'), symbol='embed_all')

    def test_unknown_names(self):
        self.assert_error('MANIM_UNKNOWN_SYMBOL', self.body('pass', 'from manim import Scene, ShowCreation'), 1, 'ShowCreation')
        self.assert_error('MANIM_UNKNOWN_SYMBOL', self.body('mn.TextMobject("x")', 'import manim as mn\nfrom manim import Scene'), 5)
        self.assert_error('UNDEFINED_NAME', self.body('self.play(ShowCreation(Square()))'), 4, 'ShowCreation')

    def test_arguments(self):
        self.assert_error('MANIM_INVALID_ARGUMENTS', self.body('Square().next_to(LEFT, UP, spacing=1)'))
        self.assert_error('MANIM_INVALID_ARGUMENTS', self.body('self.wait(1, 2, 3, 4, 5)'))
        self.assert_error('MANIM_INVALID_ARGUMENTS', self.body('Text()'))
        self.assertEqual(self.body('Square(unknown=1); Text("x", bold=1); Square().shift(UP, UP); k = {}; Square().next_to(*[1], **k)'), [])

    def test_uncertain_code_never_gives_an_error(self):
        for body in (
                'x = VMobject()\nif LEFT:\n    x = Arrow()\nx.add_tip()',
                'x = VMobject()\nfor i in range(2):\n    x.shift(UP)\n    x = Arrow()\n    x.add_tip()',
                'x = make()\nx.add_tip()',
                'x = VMobject().get_center()\nx.add_tip()',
                'x = [VMobject()][0]\nx.add_tip()',
                'x = VMobject()\nx.add_tip = print\nx.add_tip()',
                'x = VMobject()\nsetattr(x, "add_tip", print)\nx.add_tip()',
                'x = VMobject()\nif hasattr(x, "add_tip"):\n    x.add_tip()',
                'try:\n    VMobject().add_tip()\nexcept AttributeError:\n    pass',
                'if LEFT:\n    return\nVMobject().add_tip()',
                'return\nVMobject().add_tip()',
                'def f():\n    return x.add_tip()\nx = VMobject()\nx = Arrow()\nf()',
                'def f():\n    nonlocal x\n    x = Arrow()\nx = VMobject()\nf()\ng = lambda: x.add_tip()',
                'x = VMobject()\nhasattr(x, "add_tip") and x.add_tip()',
                'x = Text("a") if LEFT else Arrow()\nx.add_tip()',
                'VMobject().set_anything(1); VMobject().get_anything()',
                'exec("y = 1"); print(y)'):
            with self.subTest(body=body):
                self.assertEqual(self.codes(self.body(body, 'from manim import *\ndef make(): return Arrow()')), [])

    def test_valid_patterns_have_no_errors(self):
        findings = self.check('''
            from manim import *
            import math as m2

            class Cell(VGroup):
                def __init__(self, text, **kwargs):
                    super().__init__(**kwargs)
                    self.label = Text(text)
                    self.add_mark()

                def add_mark(self):
                    self.mark = Square().shift(UP)
                    return self

            def row(n):
                return VGroup(*[Cell(str(i)) for i in range(n)])

            class Scene07(MovingCameraScene):
                def construct(self):
                    t = ValueTracker(0)
                    cells = row(3)
                    cells.arrange_all = lambda: None
                    cells[0].label.set_fill(BLUE, opacity=0.5)
                    cells[1].add_mark().shift(UP)
                    a = Arrow(LEFT, RIGHT).add_tip().shift(UP).next_to(cells, DOWN)
                    dot = always_redraw(lambda: Text(f"{t.get_value():.1f}").next_to(a, UP))
                    a.add_updater(lambda m, dt: m.shift(RIGHT * dt))
                    self.play(Create(a), a.animate.shift(UP).set_fill(RED), t.animate.set_value(3), run_time=2)
                    for k, (x, y) in enumerate(zip([1], [2])):
                        z = {i: v for i, v in enumerate([x, y]) if v}
                    if (n := len(z)) > 1:
                        self.add(dot)
                    try:
                        pass
                    except ValueError as error:
                        print(error, n, k, __name__)
                    self.camera.frame.save_state()
                    self.helper(m2.floor(1.0))

                def helper(self, value):
                    match value:
                        case [first, *rest]:
                            print(first, rest)
            ''')
        self.assertEqual([(f['severity'], f['code']) for f in findings], [('warning', 'PERF_REDRAW_TEXT')], 'the label is slow, but valid')

    def perf(self, body, header='from manim import *'):
        findings = self.body('t = ValueTracker(0)\n' + body, header)
        self.assertEqual({f['severity'] for f in findings} - {'warning'}, set(), findings)
        return [(f['code'], f['line']) for f in findings]

    def test_slow_objects_in_callbacks(self):
        for body, code in (
                ('x = always_redraw(lambda: MathTex(str(t.get_value())))', 'PERF_REDRAW_MATHTEX'),
                ('x = always_redraw(lambda: VGroup(Dot(), Text("a")).shift(UP))', 'PERF_REDRAW_TEXT'),
                ('x = VGroup()\nx.add_updater(lambda m: m.become(DecimalNumber(t.get_value())))', 'PERF_REDRAW_NUMBER'),
                ('x = always_redraw(lambda: Matrix([[1]]))', 'PERF_REDRAW_MATRIX'),
                ('ax = Axes()\nx = always_redraw(lambda: ax.plot(lambda v: v))', 'PERF_REDRAW_PLOT'),
                ('x = always_redraw(lambda: SVGMobject("/x/y.svg"))', 'PERF_UPDATER_ASSET_LOADING'),
                ('x = VGroup()\nx.add_updater(lambda m: open("/x/y").read())', 'PERF_UPDATER_FILE_IO')):
            with self.subTest(body=body):
                self.assertEqual(self.perf(body), [(code, 5 + body.count('\n'))])
        self.assertEqual(self.perf('def bars():\n    g = VGroup()\n    for i in range(3):\n        g.add(DecimalNumber(i))\n    return g\nx = always_redraw(bars)'),
                         [('PERF_REDRAW_NUMBER', 8)], 'a named function')
        self.assertEqual(self.perf('x = always_redraw(lambda: label("a"))', 'from manim import *\ndef label(s): return MathTex(s)'),
                         [('PERF_REDRAW_MATHTEX', 6)], 'at the call in the callback, not in the helper')

    def test_cheap_callbacks_have_no_warning(self):
        for body in (
                'x = always_redraw(lambda: Dot([t.get_value(), 0, 0]))', 'x = always_redraw(lambda: Line(LEFT, RIGHT))',
                'x = MathTex("a")\nx.add_updater(lambda m: m.next_to(LEFT, UP))',
                'x = always_redraw(lambda: make(t))', 'x = Text("a")\ny = lambda: Text("b")\ny()',
                'ax = Axes()\ny = ax.plot(lambda v: v)\nself.play(Create(y), t.animate.set_value(1))'):
            with self.subTest(body=body):
                self.assertEqual(self.perf(body, 'from manim import *\nfrom math import floor as make'), [])

    def test_code_is_never_run(self):
        marker = self.job / 'ran'
        self.write('helper.py', f'open({str(marker)!r}, "w").write("x")\n')
        self.check(f'from manim import *\nimport helper\nopen({str(marker)!r}, "w")\nclass Scene07(Scene):\n'
                   f'    x = open({str(marker)!r}, "w")\n    def construct(self): pass\n')
        self.assertFalse(marker.exists())

    def test_defect_in_the_check_does_not_block(self):
        with mock.patch.object(preflight.Checker, 'check_scene', side_effect=RecursionError):
            self.assertEqual([(f['severity'], f['code']) for f in self.body('pass')], [('warning', 'CHECK_INCOMPLETE')])


@unittest.skipUnless(HAS_MANIM, 'needs Manim for this Python')
class ManimRuleTest(RuleTest):
    """The same rules with the installed Manim version."""

    loaded = None

    def api(self):
        ManimRuleTest.loaded = self.loaded or preflight.Api.load(self.job)
        return self.loaded

    def test_job_files_cannot_replace_manim(self):
        for name in ('manim.py', 'numpy.py'):
            self.write(name, 'raise SystemExit("the job code was run")\n')
        code = (f'import sys; sys.path[:0] = [{str(SCRIPTS)!r}, {str(self.job / "scenes")!r}, ""]; import pathlib, preflight\n'
                f'job = pathlib.Path({str(self.job)!r}); api = preflight.Api.load(job); print(api.module.__file__)')
        result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, cwd=self.job / 'scenes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(str(self.job), result.stdout)
        self.assert_error('LOCAL_MODULE_SHADOWS_MANIM', self.body('VMobject().add_tip()'))

    def test_examples_of_manim_have_no_false_errors(self):
        """Manim's documentation has hundreds of valid scenes. A finding must be a name that Manim really does not export."""
        module, checked = self.api().module, 0
        for path in Path(module.__file__).parent.rglob('*.py'):
            for match in re.finditer(r'^( *)\.\. manim:: .*\n((?:\1 +.*\n|\s*\n)+)', path.read_text(encoding='utf-8'), re.M):
                source = textwrap.dedent('\n'.join(line for line in match[2].split('\n') if not re.match(r'\s*:\w+:', line)))
                names = re.findall(r'^class (\w+)\([\w, ]*Scene', source, re.M)
                if not names or 'import requests' in source:
                    continue
                checked += 1
                for finding in self.check('from manim import *\n' + re.sub(rf'\b{names[-1]}\b', 'Scene07', source)):
                    self.assertEqual((finding['code'], hasattr(module, finding['symbol'])), ('UNDEFINED_NAME', False), f'{path} {names[-1]} {finding}')
        self.assertGreater(checked, 300)


INVALID = '''from manim import *

class Scene07(Scene):
    def construct(self):
        cross = VMobject(
            color=BLUE,
            stroke_width=5,
        ).set_points_as_corners([
            LEFT,
            RIGHT,
        ])

        cross.add_tip(
            tip_length=0.18,
            tip_width=0.18,
        )

        self.add(cross)
'''


class CoordinatorTest(test_render.RenderTestCase):
    """The real check with the stand-in for Manim, before the stand-in for the renderer."""

    def setUp(self):
        super().setUp()
        self.check_patch.stop()
        api = CheckCase.api(self)
        patch = mock.patch.object(preflight.Api, 'load', return_value=api)
        self.load = patch.start()
        self.addCleanup(patch.stop)

    def scene(self, scene, body='', imports=''):
        self.write(f'scenes/{scene}.py', f'from manim import *\n{imports}\nclass Scene{scene}(Scene):\n    """{body}"""\n'
                                         '    def construct(self): self.wait()\n')

    def operations(self, event, stage='preflight'):
        return [e for e in self.run_log.events()[0] if e['event'] == event and e['stage'] == stage]

    def test_scene_7_regression(self):
        for scene in ('01', '02'):
            self.scene(scene)
        self.write('scenes/07.py', INVALID)
        code, output = self.render(profile='final')
        self.assertEqual(code, 1)
        self.assertIn('ERROR MANIM_UNKNOWN_METHOD\n  Scene 07, scenes/07.py:13:15', output)
        self.assertIn('3 requested, 0 reused, 2 rendered, 0 failed, 1 blocked by preflight', output)
        self.assertEqual((self.started(), sorted(self.clips('final'))), (['01', '02'], ['01', '02']))
        failed, = self.operations('error')
        finding, = failed['metadata']['diagnostics']
        self.assertEqual((failed['scene_id'], failed['error_type'], failed['exit_code'], failed['metadata']['rendering_blocked']),
                         ('07', 'validation_failed', None, True))
        self.assertEqual((finding['line'], finding['object_type'], finding['symbol']), (13, 'manim.VMobject', 'add_tip'))
        log = self.run_log.dir / failed['log_path']
        original, clips = log.read_bytes(), self.clips('final')
        self.assertIn(b'VMobject has no add_tip()', original)
        with mock.patch.object(runlog, 'main') as merge:
            self.assertEqual(self.render('--merge', str(self.job / 'out.mp4'), profile='final')[0], 2)
        merge.assert_not_called()
        self.assertEqual(runlog.summarize(self.run_log)['scenes'][2]['final_status'], 'blocked')

        self.write('scenes/07.py', INVALID.replace('VMobject(', 'Arrow('))
        self.assertEqual(self.render(profile='final')[0], 0)
        self.assertEqual(self.started(), ['01', '02', '07'])
        self.assertEqual({s: self.clips('final')[s] for s in clips}, clips)
        self.assertEqual(log.read_bytes(), original)
        self.assertTrue(log.with_name('attempt-002.log').exists())
        with mock.patch.object(runlog, 'main', return_value=0) as merge:
            self.assertEqual(self.render('--merge', str(self.job / 'out.mp4'), profile='final')[0], 0)
        merge.assert_called_once()
        summary = runlog.summarize(self.run_log)
        checks = summary['preflight']
        self.assertEqual([checks[k] for k in ('scenes_checked', 'passed', 'failed', 'checks', 'failed_checks', 'reused', 'renders_blocked')],
                         [3, 3, 0, 4, 1, 0, 1])
        self.assertEqual((summary['scenes'][2]['final_status'], summary['scenes'][2]['failed_attempts']), ('success', 0))
        text = runlog.to_markdown(summary)
        self.assertIn('Scene 07 attempt 1: error MANIM_UNKNOWN_METHOD, scenes/07.py:13, manim.VMobject.add_tip, log preflight/07/attempt-001.log', text)

    def test_results_are_reused_until_the_code_changes(self):
        self.write('scenes/common.py', 'GAP = 1\n')
        self.scene('01', imports='from common import GAP')
        self.scene('02')
        self.rendered()
        self.assertEqual(self.load.call_count, 1, 'one import of Manim for all scenes')
        self.assertEqual(len(self.operations('finish')), 2)
        self.rendered()
        self.assertEqual(self.operations('skipped') + self.operations('start'), [], 'a valid clip needs no check')
        self.rendered(profile='final')
        self.assertEqual((len(self.operations('skipped')), len(self.operations('start')), self.load.call_count), (2, 0, 1))
        self.write('scenes/common.py', 'GAP = 2\n')
        self.rendered()
        self.assertEqual([e['scene_id'] for e in self.operations('start')], ['01'])
        self.versions['manim'] = '1.1'
        self.rendered()
        self.assertEqual([e['scene_id'] for e in self.operations('start')], ['01', '02'])
        with mock.patch.object(render, 'sha256', side_effect=lambda p, real=render.sha256: 'new' if p == preflight.__file__ else real(p)):
            self.new_run()
            self.render('--preflight-only')
        self.assertEqual(len(self.operations('start')), 2, 'a new version of the check')

    def test_failure_keeps_the_valid_clip(self):
        self.scene('07')
        self.rendered()
        clips, entry = self.clips(), self.manifest()['07']['draft']
        self.write('scenes/07.py', INVALID)
        for _ in range(2):  # A failure is not stored, so it is checked again.
            self.new_run()
            self.assertEqual(self.render()[0], 1)
            self.assertEqual((self.started(), self.clips(), self.manifest()['07']['draft']), ([], clips, entry))
            self.assertEqual(len(self.operations('error')), 1)
        self.scene('07')
        self.assertEqual(self.rendered(), [])

    def test_performance_warnings_do_not_block(self):
        self.write('scenes/01.py', 'from manim import *\nclass Scene01(Scene):\n    def construct(self):\n'
                                   '        self.add(always_redraw(lambda: MathTex("a")))\n        self.wait()\n')
        code, output = self.render()
        self.assertEqual((code, self.started()), (0, ['01']))
        self.assertIn('WARNING PERF_REDRAW_MATHTEX\n  Scene 01, scenes/01.py:4:', output)
        summary = runlog.summarize(self.run_log)
        self.assertEqual((summary['preflight']['warnings'], summary['preflight']['failed'], summary['failures']), (1, 0, []))
        self.assertIn('Scene 01 attempt 1: warning PERF_REDRAW_MATHTEX, scenes/01.py:4, MathTex', runlog.to_markdown(summary))
        self.assertEqual(self.rendered(), [], 'the clip stays valid')

    def test_check_without_a_render(self):
        self.scene('01')
        self.write('scenes/07.py', INVALID)
        self.assertEqual(self.render('--preflight-only', '--scene', '01')[0], 0)
        code, output = self.render('--preflight-only')
        self.assertEqual(code, 1)
        self.assertIn('preflight: 2 checked, 1 passed, 1 failed', output)
        self.assertEqual((self.started(), self.clips(), 'draft' in self.manifest()['01']), ([], {}, False))
        summary = runlog.summarize(self.run_log)['preflight']
        self.assertEqual((summary['renders_blocked'], summary['reused']), (0, 1))
        self.assertEqual(self.render('--runtime-check')[0], 2)

    def test_time_is_not_part_of_the_render(self):
        self.scene('01')
        original = preflight.check

        def slow(*args):
            time.sleep(0.5)
            return original(*args)
        with mock.patch.object(preflight, 'check', slow):
            self.rendered()
        stages = {s['stage']: s for s in runlog.summarize(self.run_log)['stages']}
        self.assertGreaterEqual(stages['preflight']['active_ms'], 500)
        check, start = self.operations('finish')[0], self.operations('start', 'render_draft')[0]
        self.assertLess(check['timestamp'], start['timestamp'])

    def test_scene_that_would_be_left_out(self):
        self.scene('01')
        self.write('scenes/s02_helpers.py', 'def f(): pass\n')
        self.assertEqual(self.render()[0], 0)
        self.write('scenes/s02_attention.py', 'from manim import *\nclass Attention(Scene): pass\n')
        code, output = self.render()
        self.assertEqual(code, 2)
        self.assertIn('no scene class with a name such as Scene02', output)

    def test_runtime_check_uses_the_sandbox_and_publishes_nothing(self):
        self.scene('01')
        self.scene('02', 'BROKEN')
        calls = []

        def command(job, media, path, class_name, settings, cached, sandboxed):
            calls.append((media, settings['arguments'][-1], cached, sandboxed))
            return test_render.fake_command(job, media, path, class_name, settings, cached, sandboxed)
        with mock.patch.object(render, 'manim_command', command):
            code, output = self.render('--preflight-only', '--runtime-check')
        self.assertEqual(code, 1)
        self.assertIn('runtime check: 2 checked, 1 failed', output)
        self.assertEqual([c[1:] for c in calls], [('-s', False, False)] * 2)  # The test uses --no-sandbox.
        self.assertFalse(any(c[0].is_relative_to(self.job) or c[0].exists() for c in calls))
        self.assertEqual((self.clips(), self.started()), ({}, []))
        summary = runlog.summarize(self.run_log)['preflight']
        self.assertEqual((summary['runtime_checks'], summary['runtime_failures'], summary['passed']), (2, 1, 2))


@unittest.skipUnless(HAS_MANIM and shutil.which('bwrap') and shutil.which('ffprobe'), 'needs Manim for this Python, bwrap and ffprobe')
class ManimTest(unittest.TestCase):
    def test_blocked_scene_is_corrected_and_merged(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        job = Path(temporary.name).resolve()
        (job / 'scenes').mkdir()
        good = 'from manim import *\nclass Scene01(Scene):\n    def construct(self):\n        self.play(Create(Square()), run_time=0.2)\n'
        (job / 'scenes/01.py').write_text(good)
        (job / 'scenes/07.py').write_text(INVALID)
        run = runlog.Run.create(job)

        def command(*options, code=0, profile='final'):
            result = subprocess.run([sys.executable, str(SCRIPTS / 'render.py'), '--job-dir', str(job), '--run-dir', str(run.dir),
                                     '--profile', profile, *options], capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            return result.stdout

        self.assertIn('1 rendered, 0 failed, 1 blocked', command(code=1))
        self.assertFalse((run.dir / 'render_final/07').exists())
        clip = (job / 'clips/final/01.mp4').read_bytes()
        (job / 'scenes/07.py').write_text(INVALID.replace('VMobject(', 'Arrow(').replace('self.add(cross)', 'self.add(cross); self.wait(0.2)')
                                          .replace(').set_points_as_corners([', ').put_start_and_end_on(*['))
        self.assertIn('1 reused, 1 rendered', command())
        self.assertEqual((job / 'clips/final/01.mp4').read_bytes(), clip)
        command('--merge', str(job / 'out.mp4'))
        stream = video.stream(video.probe(job / 'out.mp4'), 'video')
        self.assertEqual((stream['width'], stream['height'], stream['r_frame_rate']), (1920, 1080, '30/1'))
        # An error that only the runtime check finds, in the sandbox and without a clip.
        (job / 'scenes/02.py').write_text(good.replace('Scene01', 'Scene02').replace('Square()', 'Square(sidelength=1)'))
        command('--preflight-only', '--scene', '02', profile='draft')
        command('--preflight-only', '--runtime-check', '--scene', '02', profile='draft', code=1)
        error = next(e for e in run.events()[0] if e['event'] == 'error' and e['metadata'].get('validation_mode') == 'runtime')
        self.assertEqual((error['stage'], error['exit_code'], error['command'][0]), ('preflight', 1, 'bwrap'))
        self.assertIn('sidelength', (run.dir / error['log_path']).read_text())
        self.assertFalse((job / 'clips/draft').exists())


if __name__ == '__main__':
    unittest.main()
