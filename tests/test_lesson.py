"""Tests for scripts/lesson.py and the reference lesson. They test structure and numbers, not the quality of the teaching."""
import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_render import SCRIPTS, runlog, video

import lesson

SKILL = SCRIPTS.parent
EXAMPLE = SKILL / 'examples/attention'
HAS_MANIM = importlib.util.find_spec('manim') is not None
PLAN = '''# Lesson: test
## Source
- Paper: x
- On screen: x, scene 01
## Research problem
x
## Contributions
- `C1` (new) Sum. Problem: x. Before: x. Proposes: x. Source: p. 1. Scenes: 01, 02
## Viewer
- Knows: x
## Central question
Why?
## Concepts
1. `sum`: a. Needs: nothing.
2. `mean`: b. Needs: `sum`.
## Terms
| Term | Role | Meaning | Scene |
| --- | --- | --- | --- |
| Partial Sum | essential | a | 01 |
| Mean value | supporting | b | 02 |
| Number | background | c | - |
## Running example
x
## Formal core
x
## Visual vocabulary
| ID | Stands for |
| --- | --- |
| `dots` | numbers |
| `bar` | mean |
## Story
x
## Scenes
### Scene 01: Add
- Purpose: x
- Paper: x
- Teaches: `sum`
- Incoming: nothing
- Beats:
  1. `dots` appear → many
  2. they join → one
- Source: invented example
- Outgoing: `dots`
- Next: x
### Scene 02: Divide
- Purpose: x
- Paper: x
- Teaches: `mean`
- Incoming: `dots`
- Beats:
  1. they become a `bar` → a
  2. it gets lower → b
- Source: p. 1, Section 1
- Outgoing: `bar`
- Next: the end
## Evidence
x
## Limits
x
## Recap
x
'''


class StructureTest(unittest.TestCase):
    def assert_problem(self, old, new, *expected):
        self.assertEqual(PLAN.count(old), 1, old)
        self.assertEqual(lesson.check(PLAN.replace(old, new)), list(expected))

    def test_complete_plan(self):
        self.assertEqual(lesson.check(PLAN), [])
        for name in ('attention', 'raft'):  # A neural network and a distributed system.
            self.assertEqual(lesson.check((SKILL / 'examples' / name / 'lesson.md').read_text()), [])

    def test_template_has_every_part_but_is_not_a_plan(self):
        problems = lesson.check((SKILL / 'templates/lesson.md').read_text())
        self.assertIn('placeholders', problems[0])
        self.assertFalse([p for p in problems if 'missing' in p or 'has no' in p], problems)

    def test_missing_parts(self):
        self.assert_problem('## Limits\nx\n', '', 'Section "Limits" is missing or empty')
        self.assert_problem('- Source: p. 1, Section 1\n', '', 'Scene 02 has no "Source"')
        self.assert_problem('  2. it gets lower → b\n', '', 'Scene 02 needs at least two beats')
        self.assertIn('There are no scenes', lesson.check('# Old lesson\n## 01 One word\n- text\n'))

    def test_scene_numbers(self):
        self.assert_problem('### Scene 02', '### Scene 01', 'Scene 01 is not after the scene above it, or its number is used twice',
                            'Contribution `C1` names scene 02, which does not exist', 'Term "Mean value" names scene 02, which does not exist')
        self.assert_problem('### Scene 02', '### Second', 'Scene heading needs a number, such as "Scene 01: ...": Second: Divide',
                            'Contribution `C1` names scene 02, which does not exist', 'Term "Mean value" names scene 02, which does not exist',
                            'No scene teaches `mean`', 'No scene uses `bar` of the visual vocabulary')

    def test_contributions_and_terms(self):
        self.assert_problem('- On screen: x, scene 01\n', '', 'Source has no "On screen:": the video must name the paper')
        self.assert_problem('(new)', '(great)', 'Contribution `C1` must be (new), (adapted) or (adopted)')
        self.assert_problem('Before: x. ', '', 'Contribution `C1` has no "Before:"')
        self.assert_problem('Scenes: 01, 02', 'Scenes: 01, 07', 'Contribution `C1` names scene 07, which does not exist')
        self.assert_problem('| b | 02 |', '| b | - |', 'Term "Mean value" has no scene that shows it')
        self.assert_problem('| essential |', '| main |', 'Terms needs at least one essential term', 'Term "Partial Sum" needs a role: essential, supporting, background')

    def test_older_plan_only_needs_the_new_sections(self):
        old = PLAN
        for name in ('Research problem', 'Contributions', 'Terms', 'Formal core', 'Recap'):
            old = re.sub(rf'## {name}\n.*?(?=^## |\Z)', '', old, flags=re.M | re.S)
        old = old.replace('- Paper: x\n', '').replace('- On screen: x, scene 01\n', '- Paper: x\n')
        self.assertEqual(lesson.check(old), [f'Section "{s}" is missing or empty' for s in ('Research problem', 'Contributions', 'Terms', 'Formal core', 'Recap')])

    def test_steps_of_newer_plans(self):
        """Known, New and Depth are for all scenes or for none, so that older plans stay valid."""
        newer = re.sub(r'(- Teaches: .*\n)', r'\1- Known: x\n- New: x (demonstrated)\n- Depth: core\n', PLAN)
        self.assertEqual(newer.count('- Depth: core'), 2)
        self.assertEqual(lesson.check(newer), [])
        self.assertEqual(lesson.check(newer.replace('- Depth: core\n', '- Depth: deep\n', 1)), ['Scene 01 needs a depth: core, supporting, background'])
        self.assertEqual(lesson.check(newer.replace('- Known: x\n', '', 1)), ['Scene 01 has no "Known"'])
        only_one = PLAN.replace('- Teaches: `sum`\n', '- Teaches: `sum`\n- Depth: core\n')
        self.assertEqual(lesson.check(only_one), ['Scene 01 has no "Known"', 'Scene 01 has no "New"', 'Scene 02 has no "Known"', 'Scene 02 has no "New"', 'Scene 02 has no "Depth"'])

    def test_terms_in_the_scene_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'common.py').write_text('NAME = "mean <b>value</b>"\n')
            scene = folder / 's01.py'
            for code, expected in (('make_text("The partial-sums grow")', 'in the text of s01.py:3'),  # Case, hyphen and plural do not matter.
                                   ('check_layout(self, "partial sum", labels={"partial sum": x})', 'not found'),
                                   ('partial_sum = parts["partial sum"]', 'not found'), ('"""Partial sum"""', 'not found')):
                scene.write_text(f'class Scene01(Explainer):\n    def construct(self):\n        {code}\n')
                first, second = lesson.coverage(PLAN, folder)
                self.assertTrue(first.startswith(f'Partial Sum (scene 01, essential): {expected}'), first)
                self.assertEqual(second, 'Mean value (scene 02, supporting): the scene has no code')
            (folder / 's02.py').write_text('class Scene02(Explainer):\n    pass\n')
            self.assertIn('in the text of common.py:1', lesson.coverage(PLAN, folder)[1])

    def test_example_scenes_name_their_essential_terms(self):
        lines = lesson.coverage((EXAMPLE / 'lesson.md').read_text(), EXAMPLE / 'scenes')
        shown = [line for line in lines if re.search(r'scene 0[23]', line)]
        self.assertEqual(len(shown), 7)
        self.assertFalse([line for line in shown if 'in the text of' not in line], shown)

    def test_order_of_concepts(self):
        self.assert_problem('a. Needs: nothing', 'a. Needs: `mean`', 'Concept `sum` needs `mean`, which is not above it', 'Scene 01 teaches `sum` before `mean`')
        self.assertEqual(lesson.check(PLAN.replace('Teaches: `sum`', 'Teaches: `x`').replace('Teaches: `mean`', 'Teaches: `sum`, `mean`')),
                         ['Scene 01 teaches `x`, which is not in the list of concepts'])
        self.assertEqual(lesson.check(PLAN.replace('Teaches: `sum`', 'Teaches: `y`').replace('Teaches: `mean`', 'Teaches: `sum`').replace('Teaches: `y`', 'Teaches: `mean`')),
                         ['Scene 01 teaches `mean` before `sum`'])

    def test_scene_boundaries(self):
        self.assert_problem('- Incoming: `dots`', '- Incoming: `bar`', 'Scene 02 receives `bar`, but the scene before does not leave it')
        self.assert_problem('- Incoming: `dots`', '- Incoming: nothing, because the subject changes')
        self.assert_problem('- Outgoing: `bar`', '- Outgoing: `box`', 'Scene 02 uses `box`, which is not in the visual vocabulary')

    def test_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'lesson.md'
            for text, code in ((PLAN, 0), (PLAN.replace('## Story', '## History'), 1)):
                path.write_text(text)
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(lesson.main([str(path)]), code)


@unittest.skipUnless(importlib.util.find_spec('numpy'), 'needs NumPy')
class NumbersTest(unittest.TestCase):
    def test_running_example(self):
        """Calculate the example again without its own code, and compare the numbers that the plan names."""
        import math
        spec = importlib.util.spec_from_file_location('attention_example', EXAMPLE / 'scenes/example.py')
        example = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(example)
        query, keys, values = example.Q[example.ASKING].tolist(), example.K.tolist(), example.V.tolist()
        self.assertEqual({len(query), *map(len, keys)}, {example.D_K})
        scores = [sum(q * k for q, k in zip(query, key)) for key in keys]
        self.assertEqual((example.D_V, example.PAPER_D_K, example.PAPER_D_V), (len(values[0]), 64, 64))
        self.assertEqual((scores, example.SCORES.tolist()), ([0, 2, 6], [0, 2, 6]))
        for divisor, weights, shown in ((1, example.RAW_WEIGHTS, ['0.00', '0.02', '0.98']), (math.sqrt(4), example.WEIGHTS, ['0.04', '0.11', '0.84'])):
            powers = [math.exp(s / divisor) for s in scores]
            expected = [p / sum(powers) for p in powers]
            for a, b in zip(weights, expected):
                self.assertAlmostEqual(a, b)
            self.assertAlmostEqual(sum(weights), 1)
            self.assertEqual([f'{w:.2f}' for w in weights], shown)
            self.assertIn(', '.join(shown), (EXAMPLE / 'lesson.md').read_text())
        for output, offered in ((example.OUTPUT, values), (example.OUTPUT_BROKE, [*values[:2], example.V_BROKE.tolist()])):
            for i in (0, 1):
                self.assertAlmostEqual(output[i], sum(w * v[i] for w, v in zip(expected, offered)))
            self.assertIn(f'({output[0]:.2f}, {output[1]:.2f})', (EXAMPLE / 'lesson.md').read_text())


@unittest.skipUnless(HAS_MANIM and shutil.which('bwrap') and shutil.which('ffprobe'), 'needs Manim for this Python, bwrap and ffprobe')
class ContinuityTest(unittest.TestCase):
    def test_second_scene_continues_the_first(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        job = Path(temporary.name).resolve()
        shutil.copytree(EXAMPLE / 'scenes', job / 'scenes', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(SKILL / 'templates/visual.py', job / 'scenes')
        run = runlog.Run.create(job)

        def command(script, *options):
            result = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, options)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout
        render = ('render.py', '--job-dir', job, '--run-dir', run.dir, '--profile', 'draft')
        output = command(*render)
        self.assertNotIn('WARNING', output)
        self.assertNotIn('ERROR', output)
        self.assertEqual(runlog.summarize(run)['layout']['findings'], [])
        entries = json.loads((job / 'render-manifest.json').read_text())['scenes']
        for scene in ('02', '03'):  # A change of the numbers renders both scenes again.
            self.assertIn('scenes/example.py', entries[scene]['draft']['source_dependencies'])

        picture = Path(command('video.py', 'boundaries', job / 'clips/draft', job / 'boundaries').strip())
        self.assertEqual(picture.name, 'boundary-02-03.png')
        pixels = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(picture), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True, check=True).stdout
        width, rows = 1920, range(len(pixels) // 1920)
        left, right = (b''.join(pixels[r * width + start:r * width + start + 960] for r in rows) for start in (0, 960))
        different = sum(abs(a - b) > 40 for a, b in zip(left, right)) / len(left)
        self.assertLess(different, 0.002, 'the picture stays at the boundary')
        self.assertGreater(sum(p > 100 for p in left) / len(left), 0.005, 'and it is not empty')


class BoundariesTest(unittest.TestCase):
    def test_needs_two_clips(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(video.MergeError):
            video.boundaries(Path(tmp), Path(tmp) / 'out')


if __name__ == '__main__':
    unittest.main()
