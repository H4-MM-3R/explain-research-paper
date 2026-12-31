"""Tests for templates/visual.py with real Manim objects, and for the way its diagnostics get into the run log."""
import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import test_preflight
import test_render
from test_render import SCRIPTS, preflight, render, runlog, video

TEMPLATES = SCRIPTS.parent / 'templates'
HAS_MANIM = importlib.util.find_spec('manim') is not None
if HAS_MANIM:
    sys.path.insert(0, str(TEMPLATES))
    import manim as mn
    import numpy as np
    import visual as v


@unittest.skipUnless(HAS_MANIM, 'needs Manim for this Python')
class VisualCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        previous = mn.config.media_dir
        mn.config.media_dir = temporary.name
        cls.addClassCleanup(lambda: setattr(mn.config, 'media_dir', previous))
        mn.logger.setLevel('ERROR')

    def setUp(self):
        style = dict(v.STYLE)
        self.addCleanup(lambda: v.STYLE.update(style))
        self.scene = types.SimpleNamespace(camera=types.SimpleNamespace(), mobjects=[], time=1.5)

    def printed(self, function, *args, **kwargs):
        """Return the result and the diagnostics that render.py reads from the output."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = function(*args, **kwargs)
        return result, render.layout_results(output.getvalue())

    def check(self, *args, **kwargs):
        """Run a check. Return [(severity, code)] and the diagnostics."""
        found, layout = self.printed(v.check_layout, self.scene, *args, **kwargs)
        self.assertEqual(layout['layout_checkpoints'], 1)
        return [(f['severity'], f['code']) for f in found], layout


class ComponentTest(VisualCase):
    def test_style(self):
        self.assertEqual(v.make_text('a').get_color().to_hex().lower(), v.STYLE['text'])
        v.configure(text='#ff0000', margin=1, gap=0.5)
        self.assertEqual(v.make_text('a').get_color().to_hex().lower(), '#ff0000')
        self.assertAlmostEqual(v.safe_region().right, mn.config.frame_width / 2 - 1)
        with self.assertRaisesRegex(ValueError, 'colour'):
            v.configure(colour='#fff')

    def test_regions(self):
        frame, main, bottom = v.frame_region(), v.main_region(), v.caption_region()
        self.assertAlmostEqual(frame.width / frame.height, 16 / 9, 2)
        self.assertGreaterEqual(main.bottom, bottom.top + v.STYLE['gap'] - 1e-6)
        left, right = main.columns(3, 1)
        self.assertAlmostEqual(left.width, 3 * right.width)
        self.assertAlmostEqual(right.left - left.right, v.STYLE['gap'])
        camera = types.SimpleNamespace(frame=mn.Rectangle(width=4, height=2).shift(3 * mn.RIGHT))
        zoomed = v.frame_region(types.SimpleNamespace(camera=camera))
        self.assertEqual((round(zoomed.left, 3), round(zoomed.right, 3), round(zoomed.top, 3)), (1, 5, 1))

    def test_place_and_fit(self):
        region = v.Region(1, 5, -1, 1)
        square = v.place(mn.Square(1), region, mn.UL)
        np.testing.assert_allclose(square.get_corner(mn.UL), [1, 1, 0], atol=1e-6)
        wide = v.fit(mn.Rectangle(width=8, height=2), region)
        self.assertAlmostEqual(wide.width / wide.height, 4)
        self.assertAlmostEqual(wide.width, 4)
        self.assertAlmostEqual(v.fit(mn.Square(1), region).width, 1, msg='it never grows')

    def test_text_size_survives_scaling_and_copies(self):
        for mobject in (v.make_text('Ag'), v.make_text('d<sub>k</sub>'), v.make_label('Ag'), mn.Text('Ag', font_size=24), mn.MathTex('x^2', font_size=24),
                        v.make_equation('x', '^2', size=24)):
            self.assertAlmostEqual(v.text_sizes(mn.VGroup(mobject.copy().scale(0.5)))[0][1], 12, 1)

    def test_labels_share_a_baseline(self):
        one, two = v.make_label('nose', at=[0, 1, 0], side=mn.LEFT), v.make_label('gym', at=[2, 1, 0], side=mn.RIGHT)
        self.assertAlmostEqual(one[0].get_bottom()[1], two[2].get_bottom()[1], 1)
        self.assertAlmostEqual(one.get_left()[0], 0)
        self.assertAlmostEqual(two.get_right()[0], 2)

    def test_grid(self):
        grid = v.Grid([[1, -2, 0.5], [float('-inf'), 0, 4]], '#ff0000', row_labels=['a', 'b'], column_labels=['x', 'y', mn.MathTex('z')])
        self.assertAlmostEqual(grid.cell(0, 1).get_x() - grid.cell(0, 0).get_x(), grid.cell(0, 2).get_x() - grid.cell(0, 1).get_x())
        for i in (0, 1):
            self.assertAlmostEqual(grid.row_labels[i].get_y(), grid.row(i).get_y())
        for j in (0, 1, 2):
            self.assertAlmostEqual(grid.column_labels[j].get_x(), grid.column(j).get_x())
        self.assertAlmostEqual(grid.cell(1, 2)[0].get_fill_opacity(), 0.75)
        self.assertEqual(grid.cell(1, 0)[0].get_fill_opacity(), 0)
        self.assertEqual(grid.cell(0, 0)[0].get_fill_color().to_hex().lower(), '#ff0000')
        bright = v.Grid([[4, 1]], '#ffd84d')
        self.assertEqual([bright.cell(0, j)[1].get_color().to_hex().lower() for j in (0, 1)], [v.STYLE['background'], v.STYLE['text']])
        moved = grid.copy().shift(mn.UP)
        self.assertAlmostEqual(moved.cell(0, 0).get_y() - grid.cell(0, 0).get_y(), 1, msg='a copy has its own cells')
        self.assertEqual(v.Grid([1, 2, 3], form=None).array.shape, (1, 3))
        self.assertEqual(len(v.Grid([1, 2, 3], form=None).cell(0, 0)), 1)

    def test_nodes_and_arrows(self):
        self.assertGreater(v.make_node('a long name', width=0.5)[0].width, v.make_label('a long name').width)
        a, b = v.make_node('a'), v.make_node('b').shift(4 * mn.RIGHT + mn.UP)
        arrow = v.connect(a, b)
        self.assertAlmostEqual(arrow.get_start()[0], a.get_right()[0] + 0.08)
        self.assertAlmostEqual(arrow.get_end()[0], b.get_left()[0] - 0.08)
        bent = v.connect(a, b, [0, 3, 0], [4, 3, 0])
        np.testing.assert_allclose(bent[0].get_start(), a.get_top() + 0.08 * mn.UP, atol=1e-6)
        np.testing.assert_allclose(bent[1].get_end(), b.get_top() + 0.08 * mn.UP, atol=1e-6)

    def test_objects_work_with_animations(self):
        class Demo(v.Explainer):
            def construct(self):
                grid, formula = v.Grid([[1, 2]]), v.make_equation('a', '=', 'b', colors={2: '#ff0000'}).shift(2 * mn.UP)
                self.say('A short sentence.', mn.FadeIn(grid), mn.Write(formula), run_time=0.1)
                self.play(grid.cell(0, 1).animate.set_color('#00ff00'), mn.TransformMatchingTex(formula, v.make_equation('b', '=', 'a')), run_time=0.1)
                self.play(mn.ReplacementTransform(grid, v.Grid([[3, 4]])), mn.Create(v.connect(grid, formula)), run_time=0.1)
                self.found = v.check_layout(self, 'end', visual={'grid': grid})
        with mn.tempconfig({'dry_run': True, 'quality': 'low_quality', 'progress_bar': 'none'}), contextlib.redirect_stdout(io.StringIO()):
            scene = Demo()
            scene.render()
        self.assertGreaterEqual(scene.caption_until, 3)
        self.assertEqual(mn.ManimColor(scene.camera.background_color).to_hex().lower(), v.STYLE['background'])


class AnimationTest(VisualCase):
    def test_number_changes_digits_in_place(self):
        number = v.Number(0.12, color='#ff0000').scale(0.5).shift(2 * mn.RIGHT)
        parts, left = list(number.submobjects), number.get_left()[0]
        first = number[0].points.copy()
        number.set_value(0.19)
        np.testing.assert_array_equal(number[0].points, first)
        for value in (0.99, 0.10, 7.77):
            self.assertIs(number.set_value(value), number)
            self.assertAlmostEqual(number.get_left()[0], left, 1)
        self.assertTrue(all(a is b for a, b in zip(parts, number.submobjects)), 'Manim keeps a list of the parts during an animation')
        self.assertEqual((number.string, number.get_value()), ('7.77', 7.77))
        self.assertEqual({p.get_fill_color().to_hex().lower() for p in number}, {'#ff0000'})
        self.assertAlmostEqual(v.text_sizes(number)[0][1], v.STYLE['math'] / 2, 0)
        reference = mn.DecimalNumber(7.77, num_decimal_places=2, font_size=v.STYLE['math'] / 2)
        self.assertAlmostEqual(number.height, reference.height, 2)
        self.assertAlmostEqual(number.width, reference.width, 1)

    def test_number_formats(self):
        signed = v.Number(-1.5, '{:+.1f}')
        self.assertAlmostEqual(signed[0].get_y(), signed[1].get_y(), 1, 'the sign is at the middle of the digits')
        self.assertLess(signed[2].get_top()[1], signed[1].get_y())
        self.assertEqual(signed.set_value(20).string, '+20.0')
        count = v.Number(1, '{:.0f}', length=3)
        self.assertGreater(count.set_value(100).width, 2 * count.copy().set_value(1).width)
        self.assertEqual(count.string, '100', 'a copy is independent')
        with self.assertRaisesRegex(ValueError, 'length'):
            count.set_value(1000)
        with self.assertRaisesRegex(ValueError, 'only'):
            v.Number(1, '{:.0%}')

    def test_follow_and_release(self):
        tracker, calls = mn.ValueTracker(0), []
        dot = mn.Dot(color='#ff0000')
        other = dot.add_updater(lambda m: calls.append('other')).updaters[0]
        self.assertIs(v.follow(dot, lambda m: (calls.append('move'), m.move_to([tracker.get_value(), 0, 0])), tracker), dot)
        for _ in range(3):
            dot.update()
        self.assertEqual(calls.count('move'), 1, 'no work while the value stays the same')
        tracker.set_value(2)
        dot.update()
        self.assertEqual((calls.count('move'), dot.get_x(), dot.get_color().to_hex().lower()), (2, 2, '#ff0000'))
        v.release(mn.VGroup(dot))
        self.assertEqual(dot.updaters, [other])
        tracker.set_value(3)
        dot.update()
        self.assertEqual(dot.get_x(), 2)

    def test_object_outside_the_scene_is_reported(self):
        tracker, bar = mn.ValueTracker(1), mn.Square()
        group = v.follow(mn.VGroup(bar), lambda m: m.set_x(tracker.get_value()), tracker)
        self.assertEqual(self.printed(v.release, group)[1], {})
        v.follow(group, lambda m: m.set_x(tracker.get_value()), tracker)
        tracker.set_value(2)  # Only a part of the group is in the scene, so nothing calls the updater.
        self.assertEqual(self.printed(v.release, group)[1]['layout_codes'], ['FOLLOW_MISSED_CHANGES'])

    def test_hand_over_keeps_the_picture(self):
        class Demo(v.Explainer):
            def construct(self):
                self.dot = mn.Dot()
                self.add(self.dot)
                self.say('A sentence.')
                self.hand_over()
        with mn.tempconfig({'dry_run': True, 'quality': 'low_quality', 'progress_bar': 'none'}):
            scene = Demo()
            scene.render()
        self.assertEqual(([m for m in scene.mobjects if m.family_members_with_points()], scene.caption), ([scene.dot], None))
        self.assertGreater(scene.time, 3)

    def test_captions_do_not_jump(self):
        def baseline(string):
            return np.median([m.get_bottom()[1] for m in v.make_caption(string)[-1].family_members_with_points()])
        long = 'A longer sentence (with gaps) that needs two lines because it goes on and on for quite some more words here.'
        self.assertEqual(len(v.make_caption(long)), 2)
        self.assertAlmostEqual(baseline('no summer rain'), baseline('jogging (gym, query)'), 2)
        self.assertAlmostEqual(baseline('no summer rain'), baseline(long), 2)

    def test_examples_of_the_guide(self):
        """Run every example, and compare the result with a render that builds the objects again."""
        guide = (SCRIPTS.parent / 'references/animation.md').read_text()
        examples = guide.split('```python\n')[1:]
        self.assertEqual(len(examples), 3)
        test = self

        class Guide(v.Explainer):
            def construct(self):
                names = {**vars(v), **vars(mn), 'self': self, 'axes': mn.Axes(x_range=[0, 6, 1], y_range=[-1.5, 1.5, 1])}
                exec('from visual import *\n' + ''.join(e.split('```')[0] for e in examples), names)
                test.names = names
                self.play(mn.ReplacementTransform(names['value'], v.Number(1)), mn.FadeOut(names['dot']), run_time=0.1)
                test.assertEqual(v.check_layout(self, 'end', visual={'grid': names['grid']}, overlay={'frame': names['frame']}), [])
        with mn.tempconfig({'dry_run': True, 'quality': 'low_quality', 'progress_bar': 'none'}), contextlib.redirect_stdout(io.StringIO()):
            Guide().render()
        names = self.names
        np.testing.assert_allclose(names['dot'].get_center(), names['axes'].c2p(3, np.sin(3)), atol=1e-6)
        self.assertEqual(names['value'].string, '0.14')
        plot = names['axes'].plot(lambda x: np.sin(x + 1), x_range=[0, 6, 0.02], use_smoothing=False)
        np.testing.assert_allclose(names['wave'].get_end(), plot.get_end(), atol=1e-6)
        self.assertAlmostEqual(names['bar'].height, 1)
        np.testing.assert_allclose(names['frame'].get_center(), names['grid'].cell(0, 1).get_center(), atol=1e-6)


class CheckTest(VisualCase):
    """The first seven tests are the fixtures for defects of earlier videos."""

    def test_a_caption_overflow(self):
        long = 'Every word needs its own query, so the paper puts all queries into the rows of one matrix that a GPU can process.'
        caption, layout = self.printed(v.make_caption, long)
        self.assertEqual((len(caption), layout), (2, {}))
        self.assertLessEqual(caption.width, v.caption_region().width)
        self.assertAlmostEqual(v.text_sizes(caption)[0][1], v.STYLE['caption'], 1, 'it wraps and does not shrink')
        too_long, layout = self.printed(v.make_caption, long * 3)
        self.assertEqual(layout['layout_codes'], ['LAYOUT_CAPTION_TOO_LONG'])
        self.assertAlmostEqual(v.text_sizes(too_long)[0][1], v.STYLE['caption'], 1)

    def test_b_label_collision(self):
        target, other = mn.Square(1), v.make_text('first')
        other.next_to(target, mn.UP, buff=0.15)
        second = v.make_text('second').next_to(target, mn.UP, buff=0.15)
        codes, layout = self.check('labels', labels={'first': other, 'second': second})
        self.assertEqual(codes, [('warning', 'LAYOUT_LABEL_OVERLAP')])
        finding = layout['layout_findings'][0]
        self.assertEqual((finding['checkpoint'], finding['objects'], finding['time_s']), ('labels', ['first', 'second'], 1.5))
        self.assertGreater(finding['measured']['overlap'][0], 0.3)
        v.attach(second, target, mn.UP, avoid=[other])
        self.assertGreater(second.get_left()[0], target.get_right()[0])
        self.assertEqual(self.check('labels', labels={'first': other, 'second': second})[0], [])
        three = [other, second, mn.Square(1).next_to(second, mn.UP, buff=-0.1)]
        codes, layout = self.check('list', labels={'names': three}, required=['names'])
        self.assertEqual((codes, layout['layout_findings'][0]['objects']), ([('warning', 'LAYOUT_LABEL_OVERLAP')], ['names 2', 'names 3']))
        self.assertEqual(self.check('list', labels={'names': three}, allow=[('names', 'names')])[0], [])
        self.assertEqual(self.check('list', labels={'names': mn.VGroup(*three)})[0], [], 'a group is one object')
        walls = [mn.Square(1).shift(1.1 * d) for d in (mn.UP, mn.DOWN, mn.LEFT, mn.RIGHT)]
        _, layout = self.printed(v.attach, second, target, mn.UP, avoid=walls)
        self.assertEqual(layout['layout_codes'], ['LAYOUT_LABEL_NOT_PLACED'])

    def test_c_equation_outside_its_region(self):
        formula = v.make_equation('y', '=', 'x').move_to([v.safe_region().right + 0.42, 0, 0], aligned_edge=mn.RIGHT)
        codes, layout = self.check('formula', visual={'formula': formula}, required=['formula'])
        self.assertEqual(codes, [('error', 'LAYOUT_REQUIRED_OUT_OF_BOUNDS')])
        self.assertEqual(layout['layout_findings'][0]['measured'], {'beyond': {'right': 0.42}})
        self.assertEqual(self.check('formula', visual={'formula': formula}, required=['formula'], region=v.Region(-9, 9, -4, 4))[0], [])

    def test_d_text_inside_a_node(self):
        node = v.make_node('softmax')
        for labels in ({'word': node[1]}, {'word': v.make_text('soft').move_to(node)}):
            self.assertEqual(self.check('node', visual={'box': node[0]}, labels=labels)[0], [])
        self.assertEqual(self.check('node', visual={'node': node}, labels={'word': node[1]})[0], [], 'a part of the node')
        crossing = v.make_text('softmax').move_to(node[0].get_right())
        self.assertEqual(self.check('node', visual={'box': node[0]}, labels={'word': crossing})[0], [('warning', 'LAYOUT_LABEL_COLLISION')])

    def test_e_highlight_around_a_cell(self):
        grid = v.Grid([[1, 2], [3, 4]])
        frame = mn.SurroundingRectangle(grid.cell(0, 1), buff=-0.05)
        self.assertEqual(self.check('cell', visual={'grid': grid}, overlay={'frame': frame})[0], [])
        self.assertEqual(self.check('cell', visual={'grid': grid, 'frame': frame}, allow=[('grid', 'frame')])[0], [])
        self.assertEqual(self.check('cell', visual={'grid': grid, 'frame': frame})[0], [('warning', 'LAYOUT_VISUAL_OVERLAP')])

    def test_f_object_that_waits_outside_the_frame(self):
        waiting = mn.Square().shift(12 * mn.RIGHT)
        self.assertEqual(self.check('start', visual={'circle': mn.Circle()})[0], [], 'an object without a name is not checked')
        self.assertEqual(self.check('start', visual={'waiting': waiting})[0], [('warning', 'LAYOUT_OUT_OF_FRAME')])

    def test_g_too_much_content_for_a_region(self):
        content = mn.VGroup(*[v.make_text('a complete sentence of explanation') for _ in range(9)]).arrange(mn.DOWN)
        _, layout = self.printed(v.fit, content, v.Region(0, 2, 0, 1))
        self.assertEqual(layout['layout_codes'], ['LAYOUT_DOES_NOT_FIT'])
        self.assertAlmostEqual(v.text_sizes(content)[0][1], v.STYLE['min_text'], 1)

    def test_arrows_and_lines(self):
        a, b = v.make_node('a'), v.make_node('b').shift(3 * mn.RIGHT)
        self.assertEqual(self.check('arrow', visual={'a': a, 'b': b, 'arrow': v.connect(a, b)})[0], [])
        name = v.make_text('name').move_to(1.5 * mn.RIGHT)
        self.assertEqual(self.check('arrow', visual={'arrow': v.connect(a, b)}, labels={'name': name})[0], [('warning', 'LAYOUT_LABEL_COLLISION')])
        diagonal = mn.Line(3 * mn.DL, 3 * mn.UR)
        self.assertEqual(self.check('line', visual={'line': diagonal}, labels={'name': v.make_text('name').shift(2 * mn.UL)})[0], [],
                         'the text is in the box of the line, but not on the line')
        self.assertEqual(self.check('axes', visual={'x': mn.Line(mn.LEFT, mn.RIGHT), 'y': mn.Line(mn.UP, mn.DOWN)})[0], [])

    def test_text_size(self):
        small = v.make_text('x', size=12)
        self.assertEqual(self.check('size', labels={'x': small})[0], [('warning', 'LAYOUT_TEXT_TOO_SMALL')])
        self.assertEqual(self.check('size', labels={'x': small}, min_text=14)[0], [('error', 'LAYOUT_TEXT_TOO_SMALL')])
        self.scene.camera.frame = mn.Rectangle(width=mn.config.frame_width / 2, height=mn.config.frame_height / 2)
        self.assertEqual(self.check('zoom', labels={'x': small})[0], [], 'the camera shows it at size 24')

    def test_invalid_geometry(self):
        broken = mn.Square()
        broken.points[0, 0] = np.nan
        self.assertEqual(self.check('nan', visual={'broken': broken})[0], [('error', 'LAYOUT_NOT_FINITE')])
        self.assertEqual(self.check('empty', visual={'empty': mn.VGroup()})[0], [('warning', 'LAYOUT_EMPTY')])
        self.assertEqual(self.check('empty', visual={'empty': mn.VGroup()}, required=['empty'])[0], [('error', 'LAYOUT_EMPTY')])
        with self.assertRaisesRegex(ValueError, 'typo'):
            v.check_layout(self.scene, 'names', required=['typo'])

    def test_caption(self):
        self.scene.caption = v.make_caption('A short sentence.')
        self.assertEqual(self.check('hidden', visual={'low': mn.Square(1).move_to(self.scene.caption)})[0], [], 'the caption is not shown')
        self.scene.mobjects = [self.scene.caption]
        low = v.make_text('low').move_to(self.scene.caption)
        self.assertEqual(self.check('shown', labels={'low': low})[0], [('warning', 'LAYOUT_CAPTION_COLLISION')])
        low.next_to(self.scene.caption, mn.UP, buff=0.06)
        self.assertEqual(self.check('shown', labels={'low': low})[0], [('warning', 'LAYOUT_CAPTION_CROWDED')])
        self.assertEqual(self.check('shown', visual={'main': v.place(mn.Square(), v.main_region())})[0], [])


class DiagnosticsTest(test_render.RenderTestCase):
    """The renderer reads what a scene printed. The code of the scene is not trusted."""

    LINE = {'checkpoint': 'end', 'time': 2.0, 'objects': 2, 'ms': 1.5, 'findings': []}

    def finding(self, severity='warning', code='LAYOUT_LABEL_OVERLAP'):
        return {'severity': severity, 'code': code, 'message': 'a and b touch.', 'objects': ['a', 'b'], 'role': 'label', 'measured': {}}

    def prints(self, scene, *findings):
        """Let the stand-in for Manim print a checkpoint, as visual.py does."""
        self.scene(scene, 'PRINT ' + json.dumps({**self.LINE, 'findings': list(findings)}))

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(test_render, 'FAKE_MANIM', test_render.FAKE_MANIM.replace(
            'print("Played', 'print("[layout] " + text.split("PRINT ")[1].split(\'"""\')[0]) if "PRINT " in text else None\nprint("Played'))
        patch.start()
        self.addCleanup(patch.stop)

    def layout(self):
        return runlog.summarize(self.run_log)['layout']

    def test_warnings_do_not_block(self):
        self.prints('01', self.finding(), self.finding())
        self.prints('02')
        self.scene('03')
        code, output = self.render()
        self.assertEqual(code, 0)
        self.assertIn('WARNING LAYOUT_LABEL_OVERLAP\n  Scene 01, checkpoint end, 2.0 s\n  a and b touch.', output)
        layout = self.layout()
        self.assertEqual([layout[k] for k in ('scenes', 'checkpoints', 'errors', 'warnings', 'ms')], [2, 2, 0, 1, 3.0])
        self.assertIn('- Scene 01, end at 2.0 s: warning LAYOUT_LABEL_OVERLAP. a and b touch.', runlog.to_markdown(runlog.summarize(self.run_log)))
        self.assertEqual(self.rendered(), [])
        self.assertIsNone(self.layout())
        hit = next(e for e in self.run_log.events()[0] if e['event'] == 'skipped' and e['scene_id'] == '01')
        self.assertEqual(hit['metadata']['layout_warnings'], 1)

    def test_errors_keep_the_older_clip(self):
        self.prints('01')
        self.scene('02')
        self.rendered()
        clips, entry = self.clips(), self.manifest()['01']['draft']
        self.prints('01', self.finding('error', 'LAYOUT_NOT_FINITE'))
        self.new_run()
        code, output = self.render()
        self.assertEqual((code, self.clips()), (1, clips))
        self.assertEqual(self.manifest()['01']['draft']['fingerprint'], entry['fingerprint'])
        self.assertIn('FAILED, output validation: 1 layout error(s)', output)
        summary = runlog.summarize(self.run_log)
        self.assertEqual((summary['failures'][0]['error_type'], summary['layout']['errors']), ('validation_failed', 1))
        self.assertIn('LAYOUT_NOT_FINITE', (self.run_log.dir / summary['failures'][0]['log_path']).read_text())
        self.prints('01')
        self.assertEqual(self.rendered(), [], 'the older source matches its clip again')

    def test_untrusted_lines(self):
        many = [{**self.finding(), 'message': f'{i} ' + 'x' * 5000, 'code': 'A\x1b[31m', 'role': None} for i in range(100)]
        lines = ['[layout] {broken', '[layout] []', '[layout] {"checkpoint": "a"}', '[layout] ' + json.dumps({**self.LINE, 'ms': 'fast'}),
                 '[layout] ' + 'x' * 200_000, '[layout] ' + '[' * 5000, 'text [layout] {}', '[layout] ' + json.dumps({**self.LINE, 'findings': many[:15]})]
        result = render.layout_results('\n'.join(lines))
        self.assertEqual((result['layout_checkpoints'], len(result['layout_findings']), result['layout_codes']), (1, 15, ['A']))
        self.assertLessEqual(len(result['layout_findings'][0]['message']), 300)
        self.assertEqual(render.layout_results('no layout'), {})

    def test_visual_module_is_a_dependency(self):
        shutil.copy(TEMPLATES / 'visual.py', self.job / 'scenes/visual.py')
        self.write('scenes/common.py', 'from visual import *\nQUERY = "#111111"\n')
        self.scene('01', imports='from common import *')
        self.scene('02', imports='from visual import *')
        self.scene('03')
        self.rendered()
        self.assertEqual(self.manifest()['01']['draft']['source_dependencies'], ['scenes/01.py', 'scenes/common.py', 'scenes/visual.py'])
        self.assertEqual(self.manifest()['01']['draft']['inputs']['uncertain'], [])
        self.write('scenes/common.py', 'from visual import *\nQUERY = "#222222"\n')
        self.assertEqual(self.rendered(), ['01'])
        self.write('scenes/visual.py', (TEMPLATES / 'visual.py').read_text() + '\n# changed\n')
        self.assertEqual(self.rendered(), ['01', '02'])
        self.assertEqual(self.rendered(), [])


@unittest.skipUnless(HAS_MANIM, 'needs Manim for this Python')
class PreflightTest(test_preflight.CheckCase):
    def test_scenes_with_the_module(self):
        api = preflight.Api.load(self.job)
        for path in [TEMPLATES / 'visual.py', *(TEMPLATES / 'demo').glob('*.py')]:
            self.write(path.name, path.read_text())
        for scene in ('01', '02', '03'):
            path = next((self.job / 'scenes').glob(f's{scene}_*.py'))
            self.assertEqual(preflight.check(self.job, scene, path, f'Scene{scene}', lambda: api), [])
        wrong = self.write('s04.py', 'from common import *\nclass Scene04(Explainer):\n    def construct(self):\n        self.say("x")\n'
                                     '        self.sya("x")\n        VMobject().add_tip()\n')
        self.assertEqual([f['symbol'] for f in preflight.check(self.job, '04', wrong, 'Scene04', lambda: api)], ['sya', 'add_tip'])


@unittest.skipUnless(HAS_MANIM and shutil.which('bwrap') and shutil.which('ffprobe'), 'needs Manim for this Python, bwrap and ffprobe')
class DemoTest(unittest.TestCase):
    def test_demonstration(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        job = Path(temporary.name).resolve()
        shutil.copytree(TEMPLATES / 'demo', job / 'scenes', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(TEMPLATES / 'visual.py', job / 'scenes')
        run = runlog.Run.create(job)

        def command(*options, code=0):
            result = subprocess.run([sys.executable, str(SCRIPTS / 'render.py'), '--job-dir', str(job), '--run-dir', str(run.dir), *options],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            return result.stdout

        command('--profile', 'final')
        layout = runlog.summarize(run)['layout']
        self.assertEqual((layout['scenes'], layout['checkpoints'], layout['findings']), (3, 3, []))
        self.assertIn('3 reused', command('--profile', 'final'))
        command('--profile', 'final', '--merge', str(job / 'out.mp4'))
        stream = video.stream(video.probe(job / 'out.mp4'), 'video')
        self.assertEqual((stream['width'], stream['height'], stream['r_frame_rate']), (1920, 1080, '30/1'))
        clip = (job / 'clips/final/03.mp4').read_bytes()
        source = job / 'scenes/s03_diagram.py'
        source.write_text(source.read_text().replace('        check_layout(', '        name.shift(20 * RIGHT)\n        check_layout('))
        self.assertIn('ERROR LAYOUT_REQUIRED_OUT_OF_BOUNDS', command('--profile', 'final', '--scene', '03', code=1))
        self.assertEqual((job / 'clips/final/03.mp4').read_bytes(), clip)


if __name__ == '__main__':
    unittest.main()
