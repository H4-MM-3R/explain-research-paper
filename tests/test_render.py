"""Tests for the skill's scripts/render.py. A small Python command stands in for Manim, and JSON files for clips."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / 'skills' / 'explain-research-paper' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import preflight  # noqa: E402
import render  # noqa: E402
import resources  # noqa: E402
import runlog  # noqa: E402
import video  # noqa: E402

# Arguments: output, width, height, fps, scene file. A scene file with BROKEN fails after partial output.
FAKE_MANIM = '''
import json, pathlib, sys
output, width, height, fps, source = sys.argv[1:]
output, text = pathlib.Path(output), pathlib.Path(source).read_text()
output.parent.mkdir(parents=True, exist_ok=True)
if "SLEEP" in text:
    import re, time; time.sleep(float(re.search("SLEEP ([0-9.]+)", text)[1]))
if "SLOW" in text:
    import time; print("started", flush=True); time.sleep(60)
if "BROKEN" in text:
    output.write_text("partial"); raise ValueError("DIAGNOSTIC " + source)
if "WRONG_SIZE" in text:
    width = 10
if "WRONG_RATE" in text:
    fps = "60"
print("Played 3 animations")
output.write_text(json.dumps({"streams": [{"codec_type": "video", "width": int(width), "height": int(height),
    "r_frame_rate": fps + "/1"}], "format": {"duration": "2.0"}, "source": text}))
'''


def fake_probe(path):
    try:
        return json.loads(Path(path).read_text())
    except ValueError:
        raise subprocess.CalledProcessError(1, 'ffprobe', stderr='Invalid data') from None


def fake_command(job, media, path, class_name, settings, cached, sandboxed):
    width, height, fps = settings['width'], settings['height'], settings['fps']
    output = media / 'videos' / path.stem / f'{height}p{fps}' / f'{class_name}.mp4'
    return [sys.executable, '-c', FAKE_MANIM, *map(str, (output, width, height, fps, path))]


class RenderTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='render job ')
        self.addCleanup(temporary.cleanup)
        self.job = Path(temporary.name).resolve() / 'paper'
        (self.job / 'scenes').mkdir(parents=True)
        self.versions = {'manim': '1.0', 'python': '3.12'}
        for target, name, value in ((video, 'probe', fake_probe), (render, 'manim_command', fake_command),
                                    (render, 'package_versions', lambda packages: dict(self.versions)),
                                    (resources, 'memory', lambda: {'total_bytes': 64 << 30, 'available_bytes': 60 << 30}),
                                    (runlog, 'environment', dict)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # The scenes of these tests are not complete Manim scenes. test_preflight.py tests the check.
        self.check_patch = mock.patch.object(preflight, 'check', return_value=[])
        self.check_patch.start()
        self.addCleanup(self.check_patch.stop)
        self.new_run()

    def new_run(self):
        self.run_log = runlog.Run.create(self.job)

    def write(self, name, text):
        path = self.job / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def scene(self, scene, body='', imports=''):
        self.write(f'scenes/{scene}.py', f'{imports}\nclass Scene{scene}(Scene):\n    """{body}"""\n')

    def scenes(self, count, **kwargs):
        for i in range(1, count + 1):
            self.scene(f'{i:02}', **kwargs)

    def render(self, *options, profile='draft'):
        """Return (exit status, output)."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = render.main(['--job-dir', str(self.job), '--run-dir', str(self.run_log.dir), '--profile', profile,
                                '--no-sandbox', *options])
        return code, output.getvalue()

    def rendered(self, *options, **kwargs):
        """Render in a new run. Return the scenes that started the renderer, from the log."""
        self.new_run()
        code, output = self.render(*options, **kwargs)
        self.assertEqual(code, 0, output)
        return self.started()

    def started(self):
        return sorted(e['scene_id'] for e in self.run_log.events()[0]
                      if e['event'] == 'start' and e['stage'].startswith('render_'))

    def reasons(self):
        return {e['scene_id']: e['metadata']['cache_miss_reason'] for e in self.run_log.events()[0]
                if 'cache_miss_reason' in e['metadata']}

    def manifest(self):
        return json.loads((self.job / render.MANIFEST).read_text())['scenes']

    def clip(self, scene, profile='draft'):
        return self.job / 'clips' / profile / f'{scene}.mp4'

    def clips(self, profile='draft'):
        return {p.stem: p.read_bytes() for p in (self.job / 'clips' / profile).glob('*.mp4')}

    def cache(self, stage='render_draft'):
        return runlog.summarize(self.run_log)['render_cache'][stage]


class FingerprintTest(RenderTestCase):
    def assert_invalidates(self, change, scenes, reason):
        self.rendered()
        change()
        self.assertEqual(self.rendered(), scenes)
        self.assertEqual(set(self.reasons().values()), {reason} if scenes else set())
        self.assertEqual(self.rendered(), [])

    def test_identical_inputs_are_reused_in_a_new_run(self):
        self.scenes(2)
        self.assertEqual(self.rendered(), ['01', '02'])
        first = self.manifest()
        for path in self.job.glob('scenes/*.py'):
            os.utime(path, (1, 1))  # Modification times do not matter.
        self.assertEqual(self.rendered(), [])
        self.assertEqual(self.manifest(), first)

    def test_source_change_affects_only_its_scene(self):
        self.scenes(3)
        self.assert_invalidates(lambda: self.scene('02', 'changed'), ['02'], 'source_changed')

    def test_transitive_and_package_dependencies(self):
        self.write('scenes/parts/__init__.py', '')
        self.write('scenes/parts/colors.py', 'RED = 1')
        self.write('scenes/parts/matrix.py', 'from .colors import RED')
        self.write('scenes/common.py', 'def f():\n    from parts import matrix')
        self.scene('01', imports='from common import *')
        self.scene('02')
        self.assert_invalidates(lambda: self.write('scenes/parts/colors.py', 'RED = 2'), ['01'], 'dependency_changed')
        self.assertEqual(self.manifest()['01']['draft']['source_dependencies'],
                         ['scenes/01.py', 'scenes/common.py', 'scenes/parts/__init__.py', 'scenes/parts/colors.py',
                          'scenes/parts/matrix.py'])

    def test_named_and_declared_assets(self):
        self.write('assets/a.json', '1')
        self.write('assets/more/b.json', '1')
        self.scene('01', imports='DATA = open("assets/a.json").read()')
        self.scene('02')
        self.scene('03')
        self.write('scenes.json', json.dumps({'dependencies': {'02': ['assets/more']}}))
        self.rendered()
        self.write('assets/a.json', '2')
        self.assertEqual(self.rendered(), ['01'])
        self.write('assets/more/b.json', '2')
        self.assertEqual(self.rendered(), ['02'])
        self.write('scenes.json', json.dumps({'dependencies': {'02': ['assets/none']}}))
        self.assertIn('missing dependency', self.render()[1])

    def test_unresolved_dependencies_are_handled_conservatively(self):
        self.write('data/x.json', '1')
        self.scene('01', imports='DATA = open(NAME).read()')
        self.scene('02', imports='import importlib')
        self.scene('03')
        self.assert_invalidates(lambda: self.write('data/x.json', '2'), ['01', '02'], 'dependency_resolution_uncertain')

    def test_quality_and_version(self):
        self.scenes(1)
        self.rendered()
        self.assertEqual(self.rendered('--quality', 'm'), ['01'])
        self.assertEqual(self.reasons(), {'01': 'render_config_changed'})
        self.versions['manim'] = '1.1'
        self.assertEqual(self.rendered('--quality', 'm'), ['01'])
        self.assertEqual(self.reasons(), {'01': 'renderer_version_changed'})
        self.write('manim.cfg', '[CLI]')
        self.assertEqual(self.rendered('--quality', 'm'), ['01'])

    def test_frame_rate_changes_the_fingerprint(self):
        self.scenes(1)
        self.rendered()
        self.assertEqual(self.rendered('--fps', '30'), ['01'])
        self.assertEqual(self.reasons(), {'01': 'render_config_changed'})

    def test_draft_and_final_are_independent(self):
        self.scenes(2)
        self.rendered()
        self.assertEqual(self.rendered(profile='final'), ['01', '02'])
        self.assertEqual((self.rendered(), self.rendered(profile='final')), ([], []))
        entry = self.manifest()['01']
        self.assertNotEqual(entry['draft']['fingerprint'], entry['final']['fingerprint'])
        self.assertEqual((entry['draft']['height'], entry['final']['height']), (480, 1080))

    def test_scene_identity(self):
        self.write('scenes/part.py', 'class Scene02(Scene): pass\nclass Scene10(Scene): pass\nclass Helper: pass')
        self.scene('01')
        self.assertEqual(self.rendered(), ['01', '02', '10'])
        self.write('scenes.json', json.dumps({'order': ['10', '01', '02']}))
        self.assertEqual(self.rendered(), [], 'a new order must not invalidate clips')
        self.assertEqual(list(render.discover(self.job, render.read_config(self.job))), ['10', '01', '02'])
        self.write('scenes.json', json.dumps({'order': ['10', '01']}))
        self.assertIn('every scene once', self.render()[1])
        (self.job / 'scenes.json').unlink()
        self.write('scenes/copy.py', 'class Scene02(Scene): pass')
        self.assertIn('defined twice', self.render()[1])

    def test_stateful_code_is_found(self):
        self.write('scenes/a.py', 'f = lambda m, dt: m.rotate(dt)')
        self.write('scenes/b.py', 'import numpy as np\nx = np.random.rand()')
        self.write('scenes/c.py', 'f = lambda m: m')
        self.assertEqual([render.inspect_source(self.job / f'scenes/{n}.py', self.job)['stateful'] for n in 'abc'],
                         [True, True, False])


class ReuseTest(RenderTestCase):
    def test_damaged_clips_are_rendered_again(self):
        self.scenes(5)
        self.rendered()
        self.clip('01').unlink()
        self.clip('02').write_text('')
        self.clip('03').write_text('not a video')
        self.clip('04').write_text(self.clip('04').read_text() + ' ')  # Still readable, but modified.
        self.assertEqual(self.rendered(), ['01', '02', '03', '04'])
        self.assertEqual(self.reasons(), {'01': 'artifact_missing', '02': 'artifact_invalid', '03': 'artifact_invalid',
                                          '04': 'artifact_invalid'})
        self.assertEqual(self.cache()['invalid_entries'], 4)

    def test_unusable_manifests_never_give_a_hit(self):
        self.scenes(1)
        self.rendered()
        path = self.job / render.MANIFEST
        newer = {**json.loads(path.read_text()), 'schema_version': 99}
        for text, reason in ((json.dumps(newer), 'unsupported_manifest_version'), ('{"sch', 'manifest_unreadable'),
                             ('[]', 'manifest_unreadable')):
            path.write_text(text)
            self.assertEqual(self.rendered(), ['01'])
            self.assertEqual(self.reasons(), {'01': reason})
        self.assertEqual(len(list(self.job.glob(f'{render.MANIFEST}.*.bak'))), 3)

    def test_force_and_scene_selection(self):
        self.scenes(3)
        self.assertEqual(self.rendered('--scene', '02'), ['02'])
        self.assertEqual(self.rendered('--scene', '02', '--force'), ['02'])
        self.assertEqual(self.reasons(), {'02': 'forced_render'})
        self.assertIn('Unknown scene 9', self.render('--scene', '9')[1])

    def manim_cache(self):
        """Return the logged cache configuration and reason of each scene."""
        return {e['scene_id']: (e['metadata']['cache_config'], e['metadata']['cache_config_reason'])
                for e in self.run_log.events()[0] if e['event'] == 'finish' and e['stage'] == 'render_draft'}

    def test_manim_segments_are_kept_only_for_the_same_inputs(self):
        self.scenes(1)
        self.rendered('--manim-cache')
        segment = self.job / 'media/draft/01/segment'
        segment.write_text('x')
        self.rendered('--force', '--manim-cache')
        self.assertTrue(segment.exists())
        self.scene('01', 'changed')
        self.rendered('--manim-cache')
        self.assertFalse(segment.exists())
        segment.write_text('x')
        self.scene('01', 'BROKEN')
        self.render('--manim-cache')
        self.scene('01', 'changed')
        self.assertEqual(self.rendered('--force', '--manim-cache'), ['01'])
        self.assertFalse(segment.exists(), 'a failed render can leave partial segments')

    def test_manim_cache_is_off_unless_requested_and_safe(self):
        self.scenes(1)
        self.scene('02', imports='f = lambda m, dt: m')
        self.rendered()
        self.assertEqual(self.manim_cache(), dict.fromkeys(('01', '02'), ('disabled', 'default')))
        self.assertIsNone(self.manifest()['01']['draft']['manim_cache'])
        self.rendered('--force', '--manim-cache')
        self.assertEqual(self.manim_cache(), {'01': ('enabled', 'requested'), '02': ('disabled', 'stateful_scene')})
        self.assertIsNone(self.manifest()['02']['draft']['manim_cache'])

    def test_manim_cache_option_does_not_affect_clip_reuse(self):
        self.scenes(2)
        self.rendered()
        self.assertEqual(self.rendered('--manim-cache'), [])
        self.rendered('--force', '--manim-cache')
        self.assertEqual(self.rendered(), [])
        self.scene('01', 'changed')  # Neither setting can reuse the old clip.
        self.assertEqual(self.rendered('--manim-cache'), ['01'])
        self.scene('01', 'changed again')
        self.assertEqual(self.rendered(), ['01'])

    def test_render_without_manim_cache_removes_segments(self):
        self.scenes(1)
        self.rendered('--manim-cache')
        segment = self.job / 'media/draft/01/segment'
        for options in (['--force'], ['--force', '--manim-cache']):
            segment.write_text('x')
            self.rendered(*options)  # After the first one, no segments are known to be complete.
            self.assertFalse(segment.exists())

    def test_manim_command(self):
        mock.patch.stopall()
        path = self.job / 'scenes' / '01.py'
        settings = render.render_settings('final')
        for cached in (True, False):
            command = render.manim_command(self.job, self.job / 'media/draft/01', path, 'Scene01', settings, cached, True)
            self.assertEqual('--disable_caching' in command, not cached)
        self.assertIn('--renderer cairo --resolution 1920,1080 --fps 30 --encoder-option threads=2', ' '.join(command))
        self.assertEqual(command[:2], ['bwrap', '--unshare-all'])
        writable = [command[i + 1] for i, a in enumerate(command) if a == '--bind']
        self.assertEqual(writable, [str(self.job / 'media/draft/01')])
        self.assertNotIn(str(Path.home()), command)


class ReliabilityTest(RenderTestCase):
    def test_failure_keeps_the_previous_clip(self):
        self.scenes(2)
        self.rendered()
        clips, entry = self.clips(), self.manifest()['01']['draft']
        for body in ('BROKEN', 'WRONG_SIZE', 'WRONG_RATE'):
            self.scene('01', body)
            self.new_run()
            self.assertEqual(self.render()[0], 1)
            self.assertEqual(self.clips(), clips)
            self.assertEqual(self.manifest()['01']['draft']['fingerprint'], entry['fingerprint'])
            self.assertEqual(self.cache()['failed_renders'], 1)
        self.assertEqual(runlog.summarize(self.run_log)['failures'][0]['error_type'], 'validation_failed')
        self.scene('01')
        self.assertEqual(self.rendered(), [], 'the old source matches its old clip again')

    def test_syntax_error_affects_one_scene(self):
        self.scenes(3)
        self.write('scenes/02.py', 'class Scene02(Scene):\n    BROKEN = (')
        code, _ = self.render()
        self.assertEqual((code, sorted(self.clips())), (1, ['01', '03']))

    def test_input_change_during_the_render_is_not_published(self):
        self.scenes(1)
        original = render.Coordinator.start

        def start(coordinator, work):
            original(coordinator, work)
            self.scene('01', 'edited meanwhile')
        with mock.patch.object(render.Coordinator, 'start', start):
            code, output = self.render()
        self.assertEqual(code, 1)
        self.assertIn('inputs changed', output)
        self.assertEqual(self.clips(), {})

    def test_stop_between_publication_and_manifest_is_safe(self):
        self.scenes(1)
        self.rendered()
        self.scene('01', 'new')
        with mock.patch.object(render.Manifest, 'update', side_effect=[None, None, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                self.render()
        self.assertIn('new', self.clip('01').read_text())
        self.scene('01')  # The old manifest entry matches, but the clip belongs to the new source.
        self.assertEqual(self.rendered(), ['01'])
        self.assertEqual(self.reasons(), {'01': 'artifact_invalid'})

    def test_concurrent_manifest_updates_keep_all_entries(self):
        code = (f'import sys; sys.path.insert(0, {str(SCRIPTS)!r}); import pathlib, render\n'
                'm = render.Manifest(pathlib.Path(sys.argv[1]))\n'
                'for i in range(10): m.update(f"{sys.argv[2]}{i}", "draft", lambda e: {"status": "success"})')
        writers = [subprocess.Popen([sys.executable, '-c', code, str(self.job), str(n)]) for n in range(1, 7)]
        self.assertEqual([w.wait(60) for w in writers], [0] * 6)
        self.assertEqual(len(self.manifest()), 60)
        self.assertEqual([p.name for p in self.job.glob(f'.{render.MANIFEST}.*')], [f'.{render.MANIFEST}.lock'])

    @unittest.skipUnless(os.name == 'posix', 'POSIX signals')
    def test_interrupted_run_resumes(self):
        self.scenes(3)
        self.scene('02', 'SLOW')
        pid = os.fork()
        if not pid:  # A separate process, because the signal ends it.
            code = 1
            try:
                signal.signal(signal.SIGTERM, lambda number, _: sys.exit(128 + number))
                self.render()
            except SystemExit as e:
                code = e.code
            finally:
                os._exit(code)
        deadline = time.monotonic() + 20
        log = self.run_log.dir / 'render_draft/02/attempt-001.log'
        while not (len(self.clips()) == 2 and log.exists() and 'started' in log.read_text()
                   and len(self.manifest()) == 3 and self.manifest()['03']['draft']['status'] == 'success'
                   and self.manifest()['01']['draft']['status'] == 'success'):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        os.kill(pid, signal.SIGTERM)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 143)
        self.assertEqual([(e['scene_id'], e['error_type']) for e in self.run_log.events()[0] if e['event'] == 'error'],
                         [('02', 'interrupted')])
        for line in (self.run_log.dir / 'resources.jsonl').read_text().splitlines():
            json.loads(line)
        self.assertEqual([e['metadata']['scheduling'] for e in self.run_log.events()[0] if 'scheduling' in e['metadata']], ['start', 'end'])
        self.scene('02')
        self.assertEqual(self.rendered(), ['02'])

    @unittest.skipUnless(os.name == 'posix', 'inherited locks')
    def test_second_process_waits_for_the_same_scene(self):
        self.scenes(1)
        coordinator = render.Coordinator(mock.Mock(job_dir=self.job, run_dir=self.run_log.dir, profile='draft', quality=None,
                                                   resolution=None, fps=None, jobs=None, no_sandbox=True, force=False))
        with contextlib.redirect_stdout(io.StringIO()):
            work = coordinator.decide('01')
        code = (f'import sys; sys.path.insert(0, {str(SCRIPTS)!r}); import runlog\n'
                'f = open(sys.argv[1], "a+b"); print("waiting", flush=True); runlog.lock(f); print("locked")')
        waiting = subprocess.Popen([sys.executable, '-c', code, str(self.job / 'media/draft/01.lock')], stdout=subprocess.PIPE)
        self.addCleanup(waiting.stdout.close)
        waiting.stdout.readline()
        with self.assertRaises(subprocess.TimeoutExpired):
            waiting.wait(0.3)
        work['lock'].close()
        self.assertEqual(waiting.wait(20), 0)


class MergeGateTest(RenderTestCase):
    def merge(self, *options):
        with mock.patch.object(runlog, 'main', return_value=0) as wrapper:
            code, output = self.render('--merge', str(self.job / 'explanation.mp4'), *options, profile='final')
        if not wrapper.called:
            return code, output
        command = wrapper.call_args[0][0]
        return code, json.loads(Path(command[command.index('merge', command.index('--')) + 1]).read_text())

    def test_only_complete_and_current_sets_are_merged_in_order(self):
        self.scenes(3)
        self.assertIn('scene 01: no_manifest_entry', self.merge()[1])
        self.rendered(profile='final')
        self.write('scenes.json', json.dumps({'order': ['03', '01', '02']}))
        self.assertEqual(self.merge(), (0, [str(self.clip(s, 'final')) for s in ('03', '01', '02')]))
        self.scene('02', 'changed')
        code, output = self.merge()
        self.assertEqual(code, 2)
        self.assertIn('scene 02: source_changed', output)
        self.assertNotIn('scene 01', output)
        self.assertEqual(len(runlog.summarize(self.run_log)['warnings']), 1)


    def test_merge_uses_the_same_settings_as_the_render(self):
        self.scenes(2)
        self.rendered('--fps', '60', profile='final')
        clips = [str(self.clip(s, 'final')) for s in ('01', '02')]
        self.assertEqual(self.merge('--fps', '60'), (0, clips))
        self.assertEqual(self.merge('--quality', 'h'), (0, clips))
        self.assertIn('scene 01: render_config_changed (render); scene 02: render_config_changed', self.merge()[1])
        self.rendered('--scene', '01', profile='final')  # Now the set has 30 and 60 frames/s.
        for options, stale in (((), '02'), (('--fps', '60'), '01')):
            code, output = self.merge(*options)
            self.assertEqual(code, 2)
            self.assertIn(f'first: scene {stale}: render_config_changed', output)
        self.assertEqual(self.rendered(profile='final'), ['02'])
        self.assertEqual(self.merge(), (0, clips))


class ScheduleTest(RenderTestCase):
    def timeline(self, stage='render_draft'):
        """Return {scene: (start, end)} from the log, and the order of the starts."""
        operations = [op for op in runlog.collect_operations(self.run_log.events()[0])[0].values() if op['stage'] == stage]
        return {op['scene_id']: (op['begin'], op['end']) for op in operations}, [op['scene_id'] for op in sorted(operations, key=lambda o: o['begin'])]

    def scheduling(self, kind):
        return [e['metadata'] for e in self.run_log.events()[0] if e['metadata'].get('scheduling') == kind]

    def performance(self):
        return runlog.summarize(self.run_log)['render_performance']['render_draft']

    def test_a_slow_scene_does_not_hold_back_the_others(self):
        durations = [5, 0.6, 0.9, 1.2, 0.6, 0.9, 1.2, 0.6]
        for i, seconds in enumerate(durations, 1):
            self.scene(f'{i:02}', f'SLEEP {seconds}')
        order, original = [], render.Coordinator.start

        def start(coordinator, work):  # Log entries of two starts at almost the same time can have the other order.
            order.append(work['scene'])
            original(coordinator, work)
        with mock.patch.object(render.Coordinator, 'start', start):
            self.assertEqual(self.render('--jobs', '4')[0], 0)
        times, _ = self.timeline()
        self.assertEqual(order[:4], ['01', '02', '03', '04'])
        ends = sorted(times[s][1] for s in order[:4])
        self.assertEqual(order[4], '05')
        self.assertGreaterEqual(times['05'][0], ends[0], 'after the first free worker')
        self.assertLess(times['05'][0], ends[-1], 'no wait for the complete first group')
        performance = self.performance()
        self.assertEqual((performance['peak_concurrency'], performance['renders'], performance['worker_limit']), (4, 8, 4))
        length = {s: (end - begin).total_seconds() for s, (begin, end) in times.items()}
        batches = max(length[s] for s in order[:4]) + max(length[s] for s in order[4:])
        self.assertGreater(performance['worker_occupancy'], sum(length.values()) / (4 * batches))
        self.assertEqual(self.cache()['renders'], 8)
        with mock.patch.object(runlog, 'main', return_value=0):  # Completion order does not change the video.
            self.assertEqual(list(render.discover(self.job, {})), [f'{i:02}' for i in range(1, 9)])

    def test_long_scenes_start_first(self):
        for scene, seconds in (('01', 0), ('02', 0.8), ('03', 0.4), ('04', 0)):
            self.scene(scene, f'SLEEP {seconds}')
        self.rendered('--jobs', '1')
        self.assertEqual(self.timeline()[1], ['01', '02', '03', '04'], 'without estimates')
        self.assertEqual(self.scheduling('start')[0]['scheduling_policy'], 'scene_id')
        self.scene('05')  # Unknown, so it counts as average.
        for scene in ('02', '03'):
            self.scene(scene, 'SLEEP 0 changed')
        self.rendered('--jobs', '1')
        self.assertEqual(self.timeline()[1][0], '02')
        self.assertEqual(self.scheduling('start')[0]['scheduling_policy'], 'longest_estimated_first')
        start = next(e for e in self.run_log.events()[0] if e['event'] == 'start' and e['scene_id'] == '02' and e['stage'] == 'render_draft')
        self.assertEqual((start['metadata']['estimate_source'], start['metadata']['queue_wait_ms'] < 100), ('earlier_draft_render', True))
        self.rendered('--jobs', '1', '--scene', '01', '--scene', '05', profile='final')
        self.assertEqual({e['metadata']['estimate_source'] for e in self.run_log.events()[0] if e['event'] == 'start' and e['stage'] == 'render_final'},
                         {'earlier_draft_render'})

    def test_estimates_of_two_profiles_have_one_scale(self):
        self.scenes(3)
        self.write(render.MANIFEST, json.dumps({'schema_version': 1, 'scenes': {
            '01': {'draft': {'render_ms': 10}, 'final': {'render_ms': 100}}, '02': {'draft': {'render_ms': 20}}}}))
        coordinator = render.Coordinator(mock.Mock(job_dir=self.job, run_dir=self.run_log.dir, profile='final', quality=None, resolution=None,
                                                   fps=None))
        self.assertEqual(coordinator.estimate(['01', '02', '03']), {'01': (100, 'earlier_final_render'), '02': (200, 'earlier_draft_render')})

    def test_only_renders_use_workers_and_the_count_does_not_change_clips(self):
        self.scenes(4)
        self.scene('04', 'BLOCKED')
        with mock.patch.object(preflight, 'check', side_effect=lambda job, scene, *_: [
                {'severity': 'error', 'code': 'X', 'scene_id': scene, 'file': 'f', 'line': 1, 'column': 1, 'message': 'm', 'object_type': None,
                 'suggestion': None}] if scene == '04' else []):
            self.assertEqual(self.render('--jobs', '2', '--scene', '01')[0], 0)
            self.new_run()
            self.assertEqual(self.render()[0], 1)
        self.assertEqual(self.scheduling('start')[0]['pending_scenes'], ['02', '03'])
        self.scene('04')
        self.rendered()
        clips = self.clips()
        for jobs in ('1', '7', 'auto'):
            self.assertEqual(self.rendered('--jobs', jobs), [])
        self.assertEqual((self.clips(), self.scheduling('start')), (clips, []))
        for jobs in ('0', '-1', 'many'):
            with self.assertRaises(SystemExit):
                self.render('--jobs', jobs)

    def test_memory_pressure_pauses_and_resumes(self):
        self.scenes(5, body='SLEEP 0.5')
        self.scene('01', 'SLEEP 1.5')
        state, began = {'low': False}, time.monotonic()

        def memory():
            state['low'] = 0.3 < time.monotonic() - began and len(self.clips()) < 1  # Low until the first render ends.
            return {'total_bytes': 8 << 30, 'available_bytes': 100 << 20 if state['low'] else 7 << 30}
        original = render.Coordinator.start

        def start(coordinator, work):
            original(coordinator, work)
            time.sleep(0.4)  # The pressure begins after the first start.
        with mock.patch.object(resources, 'memory', memory), mock.patch.object(render.Coordinator, 'start', start), \
                mock.patch.object(resources, 'SETTLE_SECONDS', 0):
            code, output = self.render('--jobs', '3')
        self.assertEqual(code, 0, output)
        self.assertEqual(self.started(), ['01', '02', '03', '04', '05'], 'each scene once')
        self.assertEqual([(m['scheduling'], m['reason']) for m in self.scheduling('paused') + self.scheduling('resumed')],
                         [('paused', 'memory'), ('resumed', 'memory')])
        times, order = self.timeline()
        self.assertGreaterEqual(times[order[1]][0], times[order[0]][1], 'no start under pressure')
        self.assertGreater(self.performance()['memory_wait_ms'], 500)

    def test_constant_pressure_does_not_stop_the_work(self):
        self.scenes(3)
        with mock.patch.object(resources, 'memory', lambda: {'total_bytes': 8 << 30, 'available_bytes': 0}):
            self.assertEqual(self.rendered('--jobs', '3'), ['01', '02', '03'])
        self.assertEqual(self.performance()['peak_concurrency'], 1)

    def test_locked_scene_does_not_stop_the_others(self):
        self.scenes(3)
        self.rendered('--scene', '01')
        locked = self.job / 'media/draft/01.lock'
        with open(locked, 'a+b') as other:
            runlog.lock(other)
            process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3)'], pass_fds=[other.fileno()])
        self.addCleanup(process.wait)
        self.new_run()
        code, output = self.render()
        self.assertEqual(code, 0, output)
        self.assertIn('Another command renders 01', output)
        self.assertEqual(self.started(), ['02', '03'], 'after the other command, the clip of 01 is reused')
        hit = next(e for e in self.run_log.events()[0] if e['event'] == 'skipped' and e['scene_id'] == '01')
        self.assertLess(self.timeline()[0]['02'][1], runlog.parse_time(hit['timestamp']))
        self.assertGreater(self.performance()['lock_wait_ms'], 500)

    def test_resources_are_recorded(self):
        self.scenes(2, body='SLEEP 1.3')
        with mock.patch.object(resources, 'cpu_percent', return_value=None):  # A value that the system does not have.
            self.rendered()
        samples = [json.loads(line) for line in (self.run_log.dir / 'resources.jsonl').read_text().splitlines()]
        self.assertTrue(1 <= len(samples) <= 4, samples)
        self.assertEqual((samples[0]['running'], samples[0]['available_memory_bytes'], samples[0]['system_cpu_percent']), (2, 60 << 30, None))
        end = next(e['metadata'] for e in self.run_log.events()[0] if 'output_validation' in e['metadata'])
        self.assertGreater(end['cpu_time_ms'], 0)
        self.assertGreater(end['peak_process_rss_bytes'], 1 << 20)
        self.assertEqual(self.manifest()['01']['draft']['peak_process_rss_bytes'] > 0, True)
        performance = self.performance()
        self.assertEqual((performance['system_cpu_percent'], performance['min_available_memory_bytes']), ([None], 60 << 30))
        text = runlog.to_markdown(runlog.summarize(self.run_log))
        self.assertIn('CPU use of the computer Unavailable', text)
        size = len(samples)
        time.sleep(1.1)
        self.assertEqual(len((self.run_log.dir / 'resources.jsonl').read_text().splitlines()), size, 'no sampling after the end')


class SettingsTest(RenderTestCase):
    def test_precedence(self):
        for arguments, expected in (
                (('draft',), (854, 480, 15)), (('final',), (1920, 1080, 30)), (('final', None, None, 60), (1920, 1080, 60)),
                (('final', None, (1280, 720)), (1280, 720, 30)), (('final', 'h'), (1920, 1080, 60)),
                (('final', 'm'), (1280, 720, 30)), (('draft', 'k'), (3840, 2160, 60)), (('final', 'h', None, 30.0), (1920, 1080, 30)),
                (('final', 'h', (1280, 720)), (1280, 720, 60)), (('draft', None, None, 29.97), (854, 480, 29.97))):
            settings = render.render_settings(*arguments)
            self.assertEqual((settings['width'], settings['height'], settings['fps']), expected)
            self.assertEqual(settings['arguments'][2:], ['--resolution', '{},{}'.format(*expected), '--fps', str(expected[2]),
                                                           '--encoder-option', 'threads=2'])

    def test_invalid_settings_change_nothing(self):
        self.scenes(1)
        self.rendered()
        before = self.manifest()
        self.new_run()
        for option, values in (('--fps', ('0', '-30', 'nan', 'inf', 'fast')), ('--quality', ('x',)),
                               ('--resolution', ('1280', '1280,720', '-1280x720', '0x0', '1281x721', '1024x768', '1080x1920',
                                                 '32768x18432', '1280.0x720'))):
            for value in values:
                with self.subTest(value), self.assertRaises(SystemExit) as stopped:
                    self.render(f'{option}={value}', '--force')
                self.assertEqual(stopped.exception.code, 2)
        self.assertEqual((self.started(), self.manifest()), ([], before))
        self.assertEqual(self.rendered(), [])

    def test_equivalent_options_reuse_clips(self):
        self.scenes(1)
        self.rendered()
        self.rendered(profile='final')
        for options in (['--fps', '30'], ['--fps', '30.0', '--resolution', '1920x1080'], ['--quality', 'h', '--fps', '30'],
                        ['--resolution', '1920x1080', '--fps', '30', '--quality', 'k']):
            self.assertEqual(self.rendered(*options, profile='final'), [])
        for options in (['--fps', '60'], ['--resolution', '1280x720']):
            self.assertEqual(self.rendered(*options, profile='final'), ['01'])
            self.assertEqual(self.reasons(), {'01': 'render_config_changed'})
        self.assertEqual(self.rendered(), [], 'final settings must not affect drafts')

    def test_settings_are_logged(self):
        self.scenes(1)
        self.rendered('--quality', 'h', '--fps', '30', profile='final')
        events = [e for e in self.run_log.events()[0] if e['scene_id'] == '01' and e['stage'] == 'render_final']
        for event in (events[0], next(e for e in events if e['event'] == 'finish')):
            logged = event['metadata']
            self.assertEqual((logged['effective_resolution'], str(logged['effective_fps']), logged['quality_preset']),
                             ('1920x1080', '30', 'h'))


@unittest.skipUnless(importlib.util.find_spec('manim') and shutil.which('bwrap') and shutil.which('ffprobe'),
                     'needs Manim for this Python, bwrap and ffprobe')
class ManimTest(unittest.TestCase):
    def test_clips_have_the_requested_format(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        job = Path(temporary.name).resolve()
        (job / 'scenes').mkdir()
        (job / 'scenes/01.py').write_text('from manim import *\nclass Scene01(Scene):\n    def construct(self):\n'
                                          '        self.play(Create(Square()), run_time=0.4)\n')
        run = runlog.Run.create(job)

        def command(*options):
            result = subprocess.run([sys.executable, str(SCRIPTS / 'render.py'), '--job-dir', str(job), '--run-dir', str(run.dir),
                                     *options], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        def measured(path):
            stream = video.stream(video.probe(path), 'video')
            return stream['width'], stream['height'], stream['r_frame_rate'], int(stream['nb_frames'])

        for options, expected in ((['draft'], (854, 480, '15/1', 6)), (['final', '--fps', '60'], (1920, 1080, '60/1', 24)),
                                  (['final', '--resolution', '1280x720'], (1280, 720, '30/1', 12)),
                                  (['final'], (1920, 1080, '30/1', 12))):
            self.assertIn('1 rendered', command('--profile', *options))
            self.assertEqual(measured(job / f'clips/{options[0]}/01.mp4'), expected)
        logged = [e['metadata'] for e in run.events()[0] if e['event'] == 'finish'][-1]
        self.assertEqual([logged[k] for k in ('effective_resolution', 'effective_fps', 'resolution', 'frame_rate', 'renderer')],
                         ['1920x1080', 30, '1920x1080', '30/1', 'cairo'])
        self.assertIn('1 reused', command('--profile', 'final', '--fps', '30'))
        command('--profile', 'final', '--merge', str(job / 'out.mp4'))
        self.assertEqual(measured(job / 'out.mp4'), (1920, 1080, '30/1', 12))


class RegressionTest(RenderTestCase):
    def test_scene_3_recovery(self):
        self.scenes(5)
        self.scene('03', 'BROKEN')
        self.assertEqual(self.render(profile='final')[0], 1)
        clips = self.clips('final')
        self.assertEqual(sorted(clips), ['01', '02', '04', '05'])
        self.assertEqual(sorted(s for s, e in self.manifest().items() if e['final']['status'] == 'success'), sorted(clips))
        log = self.run_log.dir / 'render_final/03/attempt-001.log'
        original = log.read_bytes()
        self.assertIn(b'DIAGNOSTIC', original)
        with mock.patch.object(runlog, 'main') as merge:
            self.assertEqual(self.render('--merge', str(self.job / 'out.mp4'), profile='final')[0], 2)
        merge.assert_not_called()

        self.scene('03', 'fixed')
        self.assertEqual(self.render(profile='final')[0], 0)  # The same run, so attempts continue.
        self.assertEqual(self.started(), ['01', '02', '03', '03', '04', '05'])
        self.assertEqual(self.reasons()['03'], 'previous_attempt_failed')
        after = self.clips('final')
        self.assertEqual({s: after[s] for s in clips}, clips)
        self.assertEqual(log.read_bytes(), original)
        self.assertTrue(log.with_name('attempt-002.log').exists())
        self.assertEqual([e['final']['status'] for e in self.manifest().values()], ['success'] * 5)
        summary = runlog.summarize(self.run_log)
        self.assertEqual([(s['scene_id'], s['final_status']) for s in summary['scenes']][:3],
                         [('01', 'reused'), ('02', 'reused'), ('03', 'success')])
        with mock.patch.object(runlog, 'main', return_value=0) as merge:
            self.assertEqual(self.render('--merge', str(self.job / 'out.mp4'), profile='final')[0], 0)
        merge.assert_called_once()

    def test_failure_cannot_be_hidden_and_recovery_completes_the_run(self):
        self.scenes(3)
        self.scene('03', 'BROKEN')
        output = self.job / 'explanation.mp4'
        output.write_text('older valid video')

        def merge():
            return self.render('--merge', str(output), profile='final')[0]

        with mock.patch.object(video, 'merge') as helper:
            self.assertEqual(self.render(profile='final')[0], 1)
            self.assertEqual(merge(), 2)
            helper.assert_not_called()
        error = next(e for e in self.run_log.events()[0] if e['event'] == 'error')
        self.assertEqual((error['scene_id'], error['exit_code'], error['error_type']), ('03', 1, 'python_exception'))
        with self.assertRaisesRegex(runlog.RunlogError, 'no final video'):
            self.run_log.finish(runlog.RUN_OPERATION)
        log = self.run_log.dir / error['log_path']
        original = log.read_bytes()

        self.scene('03', 'fixed')
        self.assertEqual(self.render(profile='final')[0], 0)
        self.assertEqual(self.started(), ['01', '02', '03', '03'])
        main = runlog.main

        def fake_merge(arguments):  # The clips are JSON files, so replace only the merge helper.
            split = arguments.index('--')
            return main([*arguments[:split], '--', sys.executable, '-c',
                         'import sys; open(sys.argv[1], "w").write("new video")', str(output)])
        with mock.patch.object(runlog, 'main', fake_merge), mock.patch.object(runlog, 'handle_signals'):
            self.assertEqual(merge(), 0)
        self.assertEqual(output.read_text(), 'new video')
        self.run_log.finish(runlog.RUN_OPERATION)
        summary = runlog.summarize(self.run_log)
        self.assertEqual((summary['run']['status'], summary['diagnostics']), ('completed', []))
        self.assertEqual([(f['scene_id'], f['exit_code'], f['attempt']) for f in summary['failures']], [('03', 1, 1)])
        self.assertEqual(summary['render_cache']['render_final']['effective_resolution'], '1920x1080')
        self.assertEqual(log.read_bytes(), original)
        self.assertTrue(log.with_name('attempt-002.log').exists())

    def test_visual_repair(self):
        self.write('scenes/shared.py', 'GAP = 1')
        self.scenes(9)
        for scene in ('02', '04', '06'):
            self.scene(scene, imports='from shared import GAP')
        self.assertEqual(len(self.rendered()), 9)
        before = self.manifest()
        for scene in ('04', '06'):
            self.scene(scene, 'corrected', imports='from shared import GAP')
        self.assertEqual(self.rendered(), ['04', '06'])
        after, cache = self.manifest(), self.cache()
        self.assertEqual((cache['requested'], cache['reused'], cache['renders']), (9, 7, 2))
        self.assertAlmostEqual(cache['hit_rate'], 7 / 9)
        self.assertGreater(cache['estimated_avoided_render_ms'], 0)
        for scene in before:
            same = before[scene]['draft']['clip_sha256'] == after[scene]['draft']['clip_sha256']
            self.assertEqual(same, scene not in ('04', '06'))
            self.assertEqual(before[scene]['draft']['fingerprint'] == after[scene]['draft']['fingerprint'], same)
        hits = [e for e in self.run_log.events()[0] if e['event'] == 'skipped']
        self.assertEqual(len(hits), 7)
        self.assertEqual({(h['elapsed_ms'], h['metadata']['cache_status']) for h in hits}, {(None, 'hit')})
        text = runlog.to_markdown(runlog.summarize(self.run_log))
        self.assertIn('| render_draft | 854x480 at 15 fps | 9 | 7 | 78% | 2 | 0 | 0 |', text)
        self.assertIn('because of source_changed: 2', text)

        self.write('scenes/shared.py', 'GAP = 2')
        self.assertEqual(self.rendered(), ['02', '04', '06'])
        self.assertEqual(set(self.reasons().values()), {'dependency_changed'})


if __name__ == '__main__':
    unittest.main()
